"""C1 gateway core: content-addressed cache, ledger, backoff, spend cap.

Providers are blocking callables run in a thread; the gateway owns everything else.
Modes: replay (cache only, a miss raises), live (cache then provider), fresh (always provider).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

Mode = Literal["replay", "live", "fresh"]
T = TypeVar("T", bound=BaseModel)


class GatewayError(Exception):
    pass


class BudgetExceeded(GatewayError):
    pass


class CacheMiss(GatewayError):
    pass


class SchemaError(GatewayError):
    pass


class ConfigError(GatewayError):
    pass


class ProviderError(GatewayError):
    def __init__(self, msg: str, *, retriable: bool, retry_after: float | None = None, status: int | None = None):
        super().__init__(msg)
        self.retriable = retriable
        self.retry_after = retry_after
        self.status = status


@dataclass(frozen=True)
class Price:
    in_per_m: float
    out_per_m: float

    def usd(self, in_tok: int, out_tok: int) -> float:
        return (in_tok * self.in_per_m + out_tok * self.out_per_m) / 1_000_000


class Provider(Protocol):
    name: str  # provider family, e.g. "gemini"
    model: str  # model or deployment name
    price: Price | None
    embed_batch: int

    def chat(self, system: str, user: str, schema: dict | None, temperature: float | None) -> dict:
        """Blocking. Return {"text", "in_tok", "out_tok"}. Raise ProviderError."""

    def embed(self, texts: list[str]) -> dict:
        """Blocking. Return {"vectors", "in_tok"}. Raise ProviderError."""


_DDL = """
CREATE TABLE IF NOT EXISTS llm_calls (
  call_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, cache_key TEXT NOT NULL,
  provider TEXT NOT NULL, model TEXT NOT NULL, kind TEXT NOT NULL,
  in_tok INTEGER NOT NULL, out_tok INTEGER NOT NULL, usd REAL NOT NULL,
  ms REAL NOT NULL, cached INTEGER NOT NULL, status TEXT NOT NULL, error TEXT,
  ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS llm_calls_run ON llm_calls(run_id);
"""


class Ledger:
    """usd is always tokens x price, so replayed rows still show what a call cost.
    `cached=1` rows were not paid this run and do not count against the cap."""

    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        if str(path) != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(_DDL)

    def record(self, **r: Any) -> None:
        r.setdefault("error", None)
        self.db.execute(
            "INSERT INTO llm_calls VALUES (:call_id,:run_id,:cache_key,:provider,:model,:kind,"
            ":in_tok,:out_tok,:usd,:ms,:cached,:status,:error,:ts)",
            {"call_id": uuid.uuid4().hex, "ts": time.time(), **r},
        )
        self.db.commit()

    def paid_usd(self, run_id: str) -> float:
        row = self.db.execute(
            "SELECT COALESCE(SUM(usd),0) FROM llm_calls WHERE run_id=? AND cached=0 AND status='ok'", (run_id,)
        ).fetchone()
        return float(row[0])

    def totals(self, run_id: str) -> dict:
        row = self.db.execute(
            "SELECT COUNT(*),COALESCE(SUM(in_tok),0),COALESCE(SUM(out_tok),0),COALESCE(SUM(usd),0) "
            "FROM llm_calls WHERE run_id=? AND status='ok'", (run_id,)).fetchone()
        return {"calls": row[0], "in_tok": row[1], "out_tok": row[2], "usd": row[3]}


class Cache:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str, required: tuple[str, ...]) -> dict | None:
        p = self._path(key)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
            return None  # missing or corrupt: a miss; the next put rewrites it
        if not isinstance(d, dict) or any(k not in d for k in required):
            return None
        return d

    def put(self, key: str, value: dict) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex}.tmp")
        tmp.write_text(json.dumps(value), encoding="utf-8")
        os.replace(tmp, p)


def cache_key(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Gateway:
    def __init__(self, *, cache_dir: str | Path, ledger: Ledger, run_id: str, mode: Mode = "live",
                 cap_usd: float | None = None, concurrency: int = 4, max_retries: int = 8,
                 backoff_base: float = 2.0, backoff_max: float = 60.0,
                 sleep: Callable[[float], Any] = asyncio.sleep, rng: Callable[[], float] = random.random,
                 record_error_detail: bool = True):
        self.cache, self.ledger, self.run_id, self.mode = Cache(cache_dir), ledger, run_id, mode
        self.cap_usd, self.concurrency, self.max_retries = cap_usd, concurrency, max_retries
        self.backoff_base, self.backoff_max, self._sleep, self._rng = backoff_base, backoff_max, sleep, rng
        self._sems: dict[str, asyncio.Semaphore] = {}
        self._inflight: dict[str, asyncio.Future] = {}
        self._spent = ledger.paid_usd(run_id)  # resume keeps the cap honest
        self.record_error_detail = record_error_detail

    # -- public API ---------------------------------------------------------------------------
    async def generate(self, provider: Provider, system: str, user: str, output: type[T],
                       temperature: float | None = None) -> T:
        schema = output.model_json_schema()
        last: ValidationError | None = None
        for attempt in range(2):  # one repair attempt with the validation error appended
            u = user if attempt == 0 else f"{user}\n\nYour previous reply was invalid: {last}\nReturn valid JSON."
            raw = await self._chat(provider, system, u, schema, temperature)
            try:
                return output.model_validate_json(raw["text"])
            except ValidationError as e:
                last = e
        raise SchemaError(f"{provider.name}:{provider.model} output failed {output.__name__}: {last}")

    async def chat(self, provider: Provider, system: str, user: str, temperature: float | None = 0.0) -> str:
        return (await self._chat(provider, system, user, None, temperature))["text"]

    async def chat_full(self, provider: Provider, system: str, user: str, temperature: float | None = 0.0) -> dict:
        """Like chat, but returns {text, in_tok, out_tok, ms, usd}. ms is the ORIGINAL provider latency, kept in
        the cache, so a replay still reports it; usd is tokens x price."""
        r = await self._chat(provider, system, user, None, temperature)
        usd = provider.price.usd(r["in_tok"], r["out_tok"]) if provider.price else 0.0
        return {**r, "usd": usd}

    async def embed(self, provider: Provider, texts: list[str], persist: bool = True) -> list[list[float]]:
        """persist=False skips the per-text disk cache: for bulk vectors the caller stores compactly itself
        (one cached JSON file per 1536-float vector costs about 14 KB each)."""
        keys = [cache_key(provider.name, provider.model, "embed", t) for t in texts]
        found: dict[int, dict] = {}
        miss: list[int] = []
        for i, k in enumerate(keys):
            hit = self.cache.get(k, ("vector", "in_tok")) if persist and self.mode != "fresh" else None
            if hit:
                found[i] = hit
                self._log(provider, k, "embed", hit["in_tok"], 0, 0.0, cached=True)
            else:
                miss.append(i)
        if miss and self.mode == "replay":
            raise CacheMiss(f"{len(miss)} embedding(s) not in cache")
        for s in range(0, len(miss), max(1, provider.embed_batch)):
            batch = miss[s:s + provider.embed_batch]
            self._check_cap(provider)
            res, ms = await self._with_retry(provider, "embed", keys[batch[0]],
                                             lambda b=batch: provider.embed([texts[i] for i in b]))
            if len(res["vectors"]) != len(batch):
                raise ProviderError("embedding count mismatch", retriable=False)
            per = res["in_tok"] // len(batch)
            self._log(provider, keys[batch[0]], "embed", res["in_tok"], 0, ms, cached=False)
            for i, v in zip(batch, res["vectors"]):
                found[i] = {"vector": v, "in_tok": per}
                if persist:
                    self.cache.put(keys[i], found[i])
        return [found[i]["vector"] for i in range(len(texts))]

    # -- internals ----------------------------------------------------------------------------
    async def _chat(self, provider: Provider, system: str, user: str, schema: dict | None,
                    temperature: float | None) -> dict:
        key = cache_key(provider.name, provider.model, "chat", system, user, schema, temperature)
        hit = None if self.mode == "fresh" else self.cache.get(key, ("text", "in_tok", "out_tok"))
        if hit:
            self._log(provider, key, "chat", hit["in_tok"], hit["out_tok"], hit.get("ms", 0.0), cached=True)
            return hit
        if self.mode == "replay":
            raise CacheMiss(f"chat call not in cache (key {key[:12]})")
        # Single flight: identical concurrent calls (two arms that packed the same context) share one provider call,
        # so every caller gets the answer the cache keeps and a replay reproduces each arm exactly.
        if key in self._inflight:
            res = await asyncio.shield(self._inflight[key])
            self._log(provider, key, "chat", res["in_tok"], res["out_tok"], res["ms"], cached=True)
            return res
        fut = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            self._check_cap(provider)
            res, ms = await self._with_retry(provider, "chat", key,
                                             lambda: provider.chat(system, user, schema, temperature))
            res = {**res, "ms": ms}
            self.cache.put(key, res)
            self._log(provider, key, "chat", res["in_tok"], res["out_tok"], ms, cached=False)
            fut.set_result(res)
            return res
        except BaseException as e:
            fut.set_exception(e)
            fut.exception()  # mark retrieved: no "never retrieved" warning when nobody else was waiting
            raise
        finally:
            self._inflight.pop(key, None)

    def _check_cap(self, provider: Provider) -> None:
        if self.cap_usd is None:
            return
        if provider.price is None:
            raise ConfigError(f"spend cap set but no price for {provider.name}:{provider.model}")
        if self._spent >= self.cap_usd:
            raise BudgetExceeded(f"spent ${self._spent:.4f} >= cap ${self.cap_usd:.4f}")

    def _log(self, provider: Provider, key: str, kind: str, in_tok: int, out_tok: int, ms: float, *,
             cached: bool) -> None:
        usd = provider.price.usd(in_tok, out_tok) if provider.price else 0.0
        if not cached:
            self._spent += usd  # in-flight calls can overshoot the cap by up to `concurrency` calls
        self.ledger.record(run_id=self.run_id, cache_key=key, provider=provider.name, model=provider.model,
                           kind=kind, in_tok=in_tok, out_tok=out_tok, usd=usd, ms=ms,
                           cached=int(cached), status="ok")

    async def _with_retry(self, provider: Provider, kind: str, key: str,
                          fn: Callable[[], dict]) -> tuple[dict, float]:
        sem = self._sems.setdefault(provider.name, asyncio.Semaphore(self.concurrency))
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                async with sem:
                    res = await asyncio.to_thread(fn)
                return res, (time.perf_counter() - t0) * 1000
            except ProviderError as e:
                if not e.retriable or attempt == self.max_retries:
                    self.ledger.record(run_id=self.run_id, cache_key=key, provider=provider.name,
                                       model=provider.model, kind=kind, in_tok=0, out_tok=0, usd=0.0,
                                       ms=(time.perf_counter() - t0) * 1000, cached=0, status="error",
                                       error=str(e)[:1500] if self.record_error_detail else f"provider error ({e.status})")
                    raise
                delay = e.retry_after if e.retry_after is not None else min(
                    self.backoff_max, self.backoff_base * 2 ** attempt) * (0.5 + self._rng())
                await self._sleep(delay)
        raise AssertionError("unreachable")
