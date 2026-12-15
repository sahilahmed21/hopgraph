"""Live Q&A over a slice of VersionQA-Software. Passages and vectors are held in memory; the version scope is read from
the entity graph. The graph is loaded into HydraDB through SelfGraph at boot (one source at a time and a 16 MiB cache keep
HydraDB inside 512 MiB) and, once the load is verified against the corpus, `SwitchIndex` serves scope reads from HydraDB.
Until then, and if a read fails, it serves the identical rows from memory and each answer says which store it used.

Slice file (.npz): `vectors` float16 (n, dim), `rows` one JSON string (list of corpus/change rows, same order).
Retrieval is the measured `graph-dict` arm (proveit.vqs.Scoped over graph_scope(DictIndex(...))): bench/report-vqs-*.md
shows it ties a plain metadata filter, so this is version-scoped retrieval, not a claim that the graph beats a filter.
The vector side is plain dense retrieval over the same chunks. Questions that name a version the corpus lacks are
refused on the scoped side before any model call.
"""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import time
import urllib.request
from pathlib import Path

import numpy as np

from . import vqs
from .app import Service
from .retrievers import Bm25, Dense

log = logging.getLogger(__name__)
SYSTEM_LIVE = ("Answer the question using only the numbered passages. Answer in one or two short sentences, and put the "
               "numbers of the passages you used after each claim, like [1] or [1, 3]. If the passages do not contain "
               "the answer, say that they do not.")


def live_prompt(ctx, question):
    body = "\n\n".join(f"[{i}] {p.text}" for i, p in enumerate(ctx.passages, 1))
    return SYSTEM_LIVE, f"Passages:\n{body}\n\nQuestion: {question}\nAnswer:"


_READS: contextvars.ContextVar[list | None] = contextvars.ContextVar("scope_reads", default=None)
HYDRA_READ_TIMEOUT = 5.0


class SwitchIndex:
    """Entity -> source ids. Reads HydraDB once `use_hydra` is called, else the in-memory copy of the same rows, and records
    what each request read so the answer can show it."""

    def __init__(self, mem):
        self.mem, self.hydra, self.graph = mem, None, None

    def use_hydra(self, index) -> None:
        self.hydra = index

    async def passages(self, eids, cap):
        t, store = time.perf_counter(), "hydradb" if self.hydra else "memory"
        try:
            got = await asyncio.wait_for((self.hydra or self.mem).passages(eids, cap), HYDRA_READ_TIMEOUT)
        except Exception as e:  # noqa: BLE001 - a failed HydraDB read serves the same rows from memory, and says so
            if not self.hydra:
                raise
            log.warning("hydra_scope_read_failed error_type=%s", type(e).__name__)
            store, got = "memory (HydraDB read failed)", await self.mem.passages(eids, cap)
        reads = _READS.get()
        if reads is not None:
            ms = round((time.perf_counter() - t) * 1000, 1)
            reads += [{"entity": e, "sources": None if got.get(e) is None else len(got[e]), "store": store, "ms": ms}
                      for e in eids]
        return got


class LiveScoped(vqs.Scoped):
    async def retrieve(self, question, budget_tokens):
        reads: list = []
        tok = _READS.set(reads)
        try:
            ctx = await super().retrieve(question, budget_tokens)
        finally:
            _READS.reset(tok)
        ctx.trace["reads"] = reads
        ctx.trace["store"] = reads[0]["store"] if reads else "none"
        return ctx


async def attach_hydra(switch: SwitchIndex, rows: list[dict], uri: str, token: str, state: dict, *,
                       namespace: str = "vqslive") -> None:
    """Load the version graph into HydraDB, check it against the corpus, then switch scope reads to it."""
    from selfgraph import HydraDBStore, SelfGraph

    from .dsge import HydraIndex
    state["state"] = "loading"
    t = time.perf_counter()
    try:
        graph = await SelfGraph(store=HydraDBStore(uri, auth=token), namespace=namespace).__aenter__()
        res = await vqs.load_graph(graph, rows, concurrency=1)
        index = HydraIndex(graph.run_cypher, namespace)
        checked = await vqs.verify_graph(index, rows)
        if res["failed"] or checked["mismatched"]:
            raise RuntimeError(f"graph load incomplete: {len(res['failed'])} failed, {len(checked['mismatched'])} mismatched")
        switch.use_hydra(index)
        switch.graph = graph  # the SelfGraph handle: the refusal gate asks it check_answerable
        state.update(state="hydradb", sources=res["sources"], load_s=round(time.perf_counter() - t, 1))
    except Exception as e:  # noqa: BLE001 - Q&A keeps serving from memory
        log.warning("hydra_attach_failed error_type=%s", type(e).__name__)
        state.update(state="memory (HydraDB load failed)", error=type(e).__name__)


def save_slice(path: str | Path, rows: list[dict], vectors: np.ndarray, examples: list[dict] | None = None) -> None:
    np.savez_compressed(path, vectors=np.asarray(vectors, dtype=np.float16), rows=np.asarray(json.dumps(rows)),
                        examples=np.asarray(json.dumps(examples or [])))


# Order checked against the live /api/ask on 2026-12-15: these two are answered correctly by the graph
# (the first one is a case where plain RAG invents an answer), and the TensorRT change questions
# are wrong for both arms, so they go last instead of being hidden.
_FIRST = ("vr038c199be0f6", "vr06e8721b83f5")
_LAST = ("vr10c8f0b4601a", "vr11e18e4246ec")


def load_examples(path: str | Path) -> list[dict]:
    with np.load(path, allow_pickle=False) as z:
        ex = json.loads(str(z["examples"])) if "examples" in z.files else []
    return sorted(ex, key=lambda e: (e.get("id") in _LAST) - (e.get("id") in _FIRST))


def load_slice(path: str | Path) -> tuple[list[dict], np.ndarray]:
    with np.load(path, allow_pickle=False) as z:  # downloaded data: never unpickle
        rows, vec = json.loads(str(z["rows"])), z["vectors"]
    if vec.ndim != 2 or vec.shape[0] != len(rows):
        raise ValueError(f"slice has {len(rows)} rows but vectors {vec.shape}")
    return rows, vec


def fetch_slice(url: str, sha256: str, dest: str | Path, *, opener=urllib.request.urlopen, max_bytes: int = 120_000_000) -> None:
    """Download the slice over https and keep it only if its sha256 matches (it is untrusted until then)."""
    if not url.startswith("https://"):
        raise ValueError("slice url must be https")
    h, size, dest = hashlib.sha256(), 0, Path(dest)
    tmp = dest.with_suffix(".part")
    with opener(url, timeout=60) as r, tmp.open("wb") as f:
        while chunk := r.read(1 << 20):
            size += len(chunk)
            if size > max_bytes:
                tmp.unlink()
                raise ValueError("slice too large")
            h.update(chunk)
            f.write(chunk)
    if h.hexdigest() != sha256.lower():
        tmp.unlink()
        raise ValueError(f"slice sha256 {h.hexdigest()} does not match")
    tmp.replace(dest)


def _covers(label: str, token: str) -> bool:
    """A corpus version label covers a question token: same, a prefix of it (`1.21` of `1.21.0`, `1.0.0` of `1.0.0rc5`),
    or a series label (`4.x` covers `4.2.1`)."""
    return (label == token or label.startswith(token + ".") or label.startswith(token + "rc")
            or (label.endswith(".x") and token.startswith(label[:-1])))


def _named(question: str, reg: dict[str, list[str]]) -> list[str]:
    ql = question.lower()
    return [p for p, rx in vqs.PROJECT_RX.items() if p in reg and vqs.re.search(rx, ql)]


def _tokens(question: str) -> list[str]:
    out: list[str] = []
    for tok in vqs._VERSION_TOKEN.findall(question.lower()):
        t = vqs.norm_version(tok)
        if "." in t and t not in out:  # a bare number (`22`) is not a claim we can refute
            out.append(t)
    return out


def unknown_versions(question: str, reg: dict[str, list[str]]) -> list[str]:
    """Rules gate: dotted version tokens in the question that no named project has."""
    projects = _named(question, reg)
    known = {vqs.norm_version(v) for p in projects for v in reg[p]}
    return [t for t in _tokens(question) if projects and not any(_covers(k, t) for k in known)]


async def graph_unknown_versions(graph, question: str, reg: dict[str, list[str]]) -> list[str]:
    """SelfGraph gate: the same tokens, but whether `<project> <version>` exists is `check_answerable` on the version graph.
    Matching `1.21` to `1.21.0` or `4.2.1` to `4.x` is still ours (_covers): the graph matches entity names exactly."""
    projects = _named(question, reg)
    bad = []
    for t in _tokens(question) if projects else []:
        terms = [f"{p} {next((v for v in reg[p] if _covers(vqs.norm_version(v), t)), t)}" for p in projects]
        found = False
        for term in terms:
            found = found or (await graph.check_answerable(question, terms=[term])).verdict != "not_answerable"
        if not found:
            bad.append(t)
    return bad


def _refusal(question: str, reg: dict[str, list[str]], bad: list[str], gate: str) -> dict:
    named = _named(question, reg)
    have = "; ".join(f"{p}: {len(reg[p])} versions, {reg[p][0]} to {reg[p][-1]}" for p in sorted(named))
    return {"answer": f"Not covered: {', '.join(bad)} is not a version in this corpus ({have}). "
                      "Refusing instead of guessing.",
            "passages": [], "path": [], "retrieval_ms": 0.0, "reader_ms": 0.0, "refused": True, "gate": gate,
            "scope": {"projects": sorted(named), "versions": [], "scoped": True, "unknown_versions": bad,
                      "change_records": 0, "document_passages": 0}}


def refusal(question: str, reg: dict[str, list[str]]) -> dict | None:
    bad = unknown_versions(question, reg)
    return _refusal(question, reg, bad, "rules") if bad else None


async def guarded(switch: SwitchIndex, question: str, reg: dict[str, list[str]]) -> dict | None:
    """Refuse versions the corpus lacks: via SelfGraph `check_answerable` once the graph is loaded, else (or if it errors) by rules."""
    graph = switch.graph
    if graph is not None:
        try:
            bad = await graph_unknown_versions(graph, question, reg)
            return _refusal(question, reg, bad, "selfgraph") if bad else None
        except Exception as e:  # noqa: BLE001 - the rules gate answers the same question
            log.warning("answerable_gate_failed error_type=%s", type(e).__name__)
    return refusal(question, reg)


def build_service(rows: list[dict], vectors: np.ndarray, gw, *, embedder, reader, budget: int = 1000,
                  examples: list[dict] | None = None) -> Service:
    chunks = [i for i, r in enumerate(rows) if not r["pid"].startswith("chg")]
    changes = [i for i, r in enumerate(rows) if r["pid"].startswith("chg")]
    order = chunks + changes
    pool = [rows[i] for i in order]
    full = Dense(pool, np.asarray(vectors)[order].astype(np.float32), gw, embedder)
    chunk_rows = pool[: len(chunks)]
    naive = Dense(chunk_rows, full.m[: len(chunks)], gw, embedder)
    reg = vqs.registry(chunk_rows)
    from .dsge import DictIndex
    switch = SwitchIndex(DictIndex(vqs.evidence_pairs(pool)))
    graph = LiveScoped("graph-dict", Bm25(pool), full, pool, reg,
                       vqs.graph_scope(switch, reg, vqs.graph_sources(pool)[1]))
    svc = Service(naive, graph, gw, reader=reader, corpus={r["pid"]: r for r in pool}, examples=examples or [],
                  budget=budget, backend="vqs", guard=lambda q: guarded(switch, q, reg), prompt=live_prompt)
    svc.scope_switch, svc.scope_rows, svc.scope_store = switch, pool, {"state": "memory"}
    return svc
