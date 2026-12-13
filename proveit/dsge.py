"""DSGE: dense-seeded graph expansion (ARCHITECTURE.md section 6.2).

Dense retrieval picks S seed passages. The graph is asked which entities those passages mention and which
other passages mention the same entities. A neighbour p reached from seed s is boosted by sim(s) * sim(p), so
a neighbour the question itself resembles is promoted and an unrelated one is not (the "gate"). Final score is
sim(p) + lam * boost(p). lam = 0 is exactly the dense arm.

The graph side is a GraphIndex with two backends reading the same SelfGraph `Evidence` rows (source_id = our pid,
target_id = entity id): HydraIndex (HydraDB Cypher, the product) and DictIndex (plain dicts, the control).
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import defaultdict
from typing import Any, Awaitable, Callable, Iterable, Protocol

from .pack import Context, Passage, pack

def valid_id(s: str) -> bool:
    """Ids go into Cypher string literals. They are our hex pids and SelfGraph entity slugs, which can hold
    non-ASCII letters (place:cévennes) and quotes. Accept any non-empty printable string, escape it in `lit`."""
    return isinstance(s, str) and s != "" and s.isprintable()


def lit(s: str) -> str:
    """A Cypher single-quoted string literal for a validated id (HydraDB accepts \\ and \' escapes, tested)."""
    if not valid_id(s):
        raise ValueError(f"unsafe id for Cypher literal: {s!r}")
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


# Declared before any run (ARCHITECTURE D6): (seeds, lambda, hub cap). Chosen on the tune split only.
GRID = [(s, lam, h) for s in (3, 5) for lam in (0.3, 0.6, 1.0) for h in (10, 30)]


def select(results: dict[tuple[int, float, int], float]) -> tuple[int, float, int]:
    """Highest tune all-gold; ties go to fewer seeds, then smaller lambda, then smaller hub cap."""
    return min(results, key=lambda k: (-results[k], k[0], k[1], k[2]))


class GraphIndex(Protocol):
    async def mentions(self, pids: list[str]) -> dict[str, list[str]]:
        """pid -> entity ids it mentions (relation targets dropped), in stable order."""

    async def passages(self, eids: list[str], cap: int) -> dict[str, list[str] | None]:
        """entity id -> pids mentioning it, or None when more than `cap` pids do (a hub)."""


class DictIndex:
    def __init__(self, rows: Iterable[tuple[str, str]]):
        self._m: dict[str, list[str]] = defaultdict(list)
        self._p: dict[str, list[str]] = defaultdict(list)
        for pid, tgt in rows:
            if tgt.startswith("relation:"):
                continue
            if tgt not in self._m[pid]:
                self._m[pid].append(tgt)
                self._p[tgt].append(pid)

    async def mentions(self, pids):
        return {p: list(self._m.get(p, [])) for p in pids}

    async def passages(self, eids, cap):
        out: dict[str, list[str] | None] = {}
        for e in eids:
            ps = self._p.get(e, [])
            out[e] = None if len(ps) > cap else list(ps)
        return out


Cypher = Callable[[str], Awaitable[Any]]  # SelfGraph.run_cypher: returns an object with `.rows` (list of dicts)

_NS = re.compile(r"^[A-Za-z0-9_\-]+$")


class HydraIndex:
    """Equality queries only, namespace filter on every one: `source_id IN [...]` scans for ~8 s on HydraDB while
    one equality seek takes ~35 ms (RESEARCH 12). Raw Cypher is not namespace-scoped, hence the `ns` predicate."""

    def __init__(self, run_cypher: Cypher, namespace: str, concurrency: int = 16):
        if not _NS.match(namespace):
            raise ValueError(f"unsafe namespace: {namespace!r}")
        self._run, self._ns, self._sem = run_cypher, namespace, asyncio.Semaphore(concurrency)

    async def _rows(self, q: str) -> list[dict]:
        async with self._sem:
            return list((await self._run(q)).rows)

    async def mentions(self, pids):
        lits = {p: lit(p) for p in pids}  # validates every id before any query is sent

        async def one(p):
            rows = await self._rows(f"MATCH (v:Evidence) WHERE v.source_id = {lits[p]} AND NOT v.ns <> '{self._ns}' "
                                    f"RETURN v.target_id AS t")
            seen: list[str] = []
            for r in rows:
                if not r["t"].startswith("relation:") and r["t"] not in seen:
                    seen.append(r["t"])
            return p, seen

        return dict(await asyncio.gather(*[one(p) for p in lits]))

    async def passages(self, eids, cap):
        lits = {e: lit(e) for e in eids}

        async def one(e):
            rows = await self._rows(f"MATCH (v:Evidence) WHERE v.target_id = {lits[e]} AND NOT v.ns <> '{self._ns}' "
                                    f"RETURN v.source_id AS s LIMIT {int(cap) * 4 + 1}")
            seen: list[str] = []
            for r in rows:
                if r["s"] not in seen:
                    seen.append(r["s"])
            return e, (None if len(seen) > cap else seen)

        return dict(await asyncio.gather(*[one(e) for e in lits]))


class DSGE:
    def __init__(self, dense: Any, index: GraphIndex, *, seeds: int = 5, lam: float = 0.6, hub_cap: int = 10,
                 name: str = "dsge"):
        self.dense, self.index, self.seeds, self.lam, self.hub_cap, self.name = dense, index, seeds, lam, hub_cap, name

    async def prepare(self, questions: list[dict]) -> None:
        await self.dense.prepare(questions)

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        ranked = await self.dense.passages(question)  # best first, score = cosine similarity
        sim = {p.pid: p.score for p in ranked}
        seeds = [p.pid for p in ranked[: self.seeds]]
        g0 = time.perf_counter()
        ments = await self.index.mentions(seeds) if self.lam else {}
        eids = sorted({e for es in ments.values() for e in es})
        nbrs = await self.index.passages(eids, self.hub_cap) if eids else {}
        graph_ms = (time.perf_counter() - g0) * 1000
        boost: dict[str, float] = {}
        via: dict[str, tuple[str, str]] = {}
        for s in seeds:
            for e in ments.get(s, []):
                for p in nbrs.get(e) or []:
                    if p == s or p not in sim:
                        continue
                    b = sim[s] * sim[p]
                    if b > boost.get(p, 0.0):
                        boost[p], via[p] = b, (s, e)
        scored = [Passage(p.pid, p.text, p.score + self.lam * boost.get(p.pid, 0.0),
                          f"graph: seed {via[p.pid][0]} -{via[p.pid][1]}-> {p.pid}" if p.pid in via else "dense")
                  for p in ranked]
        scored.sort(key=lambda p: (-p.score, p.pid))
        ctx = pack(scored, budget_tokens)
        packed = set(ctx.pids)
        ctx.trace = {
            "seeds": seeds, "entities": eids, "graph_ms": graph_ms,
            "hubs_skipped": [e for e, ps in nbrs.items() if ps is None],
            "path": [{"seed_pid": via[p][0], "entity": via[p][1], "pid": p} for p in boost if p in packed and p not in seeds],
            "no_seeds": not seeds, "fallback": False,
        }
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx


def evidence_rows(snapshot) -> list[tuple[str, str]]:
    """(pid, target id) for every Evidence node of a SelfGraph snapshot JSONL (`export_snapshot_file`)."""
    import json

    out = []
    with open(snapshot, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("kind") == "node" and r.get("label") == "Evidence":
                p = r["props"]
                if p.get("source_id") and p.get("target_id"):
                    out.append((p["source_id"], p["target_id"]))
    return out
