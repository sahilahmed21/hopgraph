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
import hashlib
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Protocol

import numpy as np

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


def link_items(snapshot, unit: str) -> list[tuple[str, list[str]]]:
    """(text, entity ids) of every item a question can be matched to, from a SelfGraph snapshot JSONL: entity names
    (`entity`) or "subject predicate object" per entity-to-entity relation (`fact`). Sorted, so runs are deterministic."""
    import json

    if unit not in ("entity", "fact"):
        raise ValueError(f"unit must be 'entity' or 'fact', got {unit!r}")
    names: dict[str, str] = {}
    edges: list[tuple[str, str, str]] = []
    with open(snapshot, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("kind") == "node" and r.get("label") == "Entity":
                names[r["props"]["id"]] = r["props"].get("name") or r["props"]["id"]
            elif r.get("kind") == "edge" and r.get("from_label") == "Entity" and r.get("to_label") == "Entity":
                edges.append((r["from_id"], r["type"], r["to_id"]))
    if unit == "entity":
        return sorted((n, [i]) for i, n in names.items())
    return sorted((f"{names.get(a, a)} {t.replace('_', ' ').lower()} {names.get(b, b)}", [a, b]) for a, t, b in edges)


class FactLink:
    """Question-to-graph link: embeds the question, finds the `k` closest items (entity names or facts) and returns
    (cosine, entity ids) for each. Item vectors are computed once and kept in an npz file keyed by their text."""

    def __init__(self, items: list[tuple[str, list[str]]], vectors: np.ndarray, gateway, embedder, k: int):
        self.items, self.gw, self.emb, self.k = items, gateway, embedder, k
        norm = np.linalg.norm(vectors, axis=1, keepdims=True)
        self.m = vectors / np.where(norm == 0, 1, norm)

    @classmethod
    async def build(cls, items, gateway, embedder, k: int, cache: Path | None = None, chunk: int = 512) -> "FactLink":
        texts = [t for t, _ in items]
        key = hashlib.sha256(("\n".join(texts) + f"|{embedder.name}:{embedder.model}").encode()).hexdigest()
        if cache is not None and Path(cache).exists():
            d = np.load(cache)
            if str(d["key"]) == key:
                return cls(items, d["vectors"], gateway, embedder, k)
        parts = await asyncio.gather(*[gateway.embed(embedder, texts[i:i + chunk], persist=False)
                                       for i in range(0, len(texts), chunk)])
        vectors = np.asarray([v for p in parts for v in p], dtype=np.float32)
        if cache is not None:
            Path(cache).parent.mkdir(parents=True, exist_ok=True)
            np.savez(cache, key=np.array(key), vectors=vectors)
        return cls(items, vectors, gateway, embedder, k)

    async def top(self, question: str) -> list[tuple[float, list[str]]]:
        if not self.k:
            return []
        q = np.asarray((await self.gw.embed(self.emb, [question]))[0], dtype=np.float32)
        q = q / (np.linalg.norm(q) or 1.0)
        sims = self.m @ q
        return [(float(sims[i]), self.items[i][1]) for i in np.argsort(-sims, kind="stable")[: self.k]]


class DSGE:
    def __init__(self, dense: Any, index: GraphIndex, *, seeds: int = 5, lam: float = 0.6, hub_cap: int = 10,
                 name: str = "dsge", link: FactLink | None = None):
        self.dense, self.index, self.seeds, self.lam, self.hub_cap, self.name = dense, index, seeds, lam, hub_cap, name
        self.link = link  # optional question-to-graph seeds (bench/prereg-link.md); None = plain DSGE

    async def prepare(self, questions: list[dict]) -> None:
        await self.dense.prepare(questions)

    async def score(self, question: str, ranked: list[Passage]) -> tuple[list[Passage], dict]:
        """Expand from the top `seeds` of `ranked` (best first, score = cosine) and return the rescored ranking and trace."""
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
        if self.link is not None:  # same gate as a seed boost: the item's cosine times the passage's own cosine
            hits = await self.link.top(question)
            leids = sorted({e for _, es in hits for e in es})
            lnbrs = await self.index.passages(leids, self.hub_cap) if leids else {}
            for s_item, es in hits:
                for e in es:
                    for p in lnbrs.get(e) or []:
                        if p in sim and s_item * sim[p] > boost.get(p, 0.0):
                            boost[p], via[p] = s_item * sim[p], ("link", e)
        scored = [Passage(p.pid, p.text, p.score + self.lam * boost.get(p.pid, 0.0),
                          f"graph: seed {via[p.pid][0]} -{via[p.pid][1]}-> {p.pid}" if p.pid in via else "dense")
                  for p in ranked]
        scored.sort(key=lambda p: (-p.score, p.pid))
        trace = {"seeds": seeds, "entities": eids, "graph_ms": graph_ms, "boost": boost,
                 "hubs_skipped": [e for e, ps in nbrs.items() if ps is None],
                 "no_seeds": not seeds, "fallback": False, "via": via}
        return scored, trace

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        ranked = await self.dense.passages(question)  # best first, score = cosine similarity
        scored, tr = await self.score(question, ranked)
        ctx = pack(scored, budget_tokens)
        packed, boost, via = set(ctx.pids), tr.pop("boost"), tr.pop("via")
        ctx.trace = {**tr, "path": [{"seed_pid": via[p][0], "entity": via[p][1], "pid": p}
                                    for p in boost if p in packed and p not in tr["seeds"]]}
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx


class DSGE2Hop:
    """Graph expansion on top of the `dense-2hop` follow-up query (bench/prereg-2hop.md).
    Variant A: RRF of dense(question), dense(follow-up), DSGE(question). Variant B: RRF of DSGE(question), DSGE(follow-up)."""
    RRF_K = 60

    def __init__(self, twohop: Any, graph: DSGE, variant: str = "A", depth: int = 100, name: str = "dsge-2hop"):
        self.twohop, self.graph, self.variant, self.depth, self.name = twohop, graph, variant, depth, name

    async def prepare(self, questions: list[dict]) -> None:
        await self.graph.prepare(questions)

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        dense = self.graph.dense
        first = await dense.passages(question)
        follow, usd = await self.twohop.follow_up(question, first)
        second = await dense.passages(follow) if follow else []
        g1, tr = await self.graph.score(question, first)
        rankings = [g1, second] if self.variant == "A" else [g1]
        if self.variant == "A":
            rankings.append(first)
        elif second:
            rankings.append((await self.graph.score(follow, second))[0])
        fused: dict[str, float] = {}
        by_pid: dict[str, Passage] = {}
        for ranking in rankings:
            for rank, p in enumerate(ranking[: self.depth]):
                fused[p.pid] = fused.get(p.pid, 0.0) + 1.0 / (self.RRF_K + rank + 1)
                by_pid.setdefault(p.pid, p)
        order = sorted(fused, key=lambda k: (-fused[k], k))
        ctx = pack([Passage(k, by_pid[k].text, fused[k], by_pid[k].why) for k in order], budget_tokens)
        ctx.extra_usd = usd
        ctx.trace = {"follow_up": follow, "empty_follow_up": not follow, "variant": self.variant,
                     "seeds": tr["seeds"], "graph_ms": tr["graph_ms"], "path": []}
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx


class DSGERoute:
    """Question-text router (bench/prereg-router.md): two named things being compared go to plain graph expansion,
    everything else to graph expansion on the follow-up query. No gold label is used."""
    RX = re.compile(r"\b(or|both|same)\b", re.I)

    def __init__(self, plain: DSGE, combined: DSGE2Hop, name: str = "dsge-route"):
        self.plain, self.combined, self.name = plain, combined, name

    async def prepare(self, questions: list[dict]) -> None:
        await self.plain.prepare(questions)

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        compare = bool(self.RX.search(question))
        ctx = await (self.plain if compare else self.combined).retrieve(question, budget_tokens)
        ctx.trace = {**ctx.trace, "route": "dsge-dict" if compare else "dsge-2hop"}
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
