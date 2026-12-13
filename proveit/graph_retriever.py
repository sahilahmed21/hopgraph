"""C4 graph retrieval packer and the C3 plain-store control.

SelfGraph supplies seeds and the subgraph (`retrieve`), and `relations.evidence` supplies the source_id of
each supporting paragraph. SelfGraph's own passage list is NOT used: it is re-scored by BM25 against the
question (retrieval.py:1360-1440), which ties BM25. We order evidence by hop distance from the seeds instead.
source_id = pid, so passage text comes from our own corpus (SelfGraph has no chunk-read API).

Both arms share `order_relations`, so the plain-store control differs only in WHERE the facts live
(a Python dict) and how seeds are found, which is what makes it a fair control for "does the graph matter".
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Awaitable, Callable

import numpy as np

from .metrics import normalize
from .pack import Context, Passage, pack

Fill = Callable[[str], Awaitable[list[Passage]]]


def order_relations(seeds: list[tuple[str, float]], rels: list[tuple[str, str, str]],
                    r_max: int) -> list[tuple[str, int]]:
    """Undirected multi-source BFS from the seeds over (rel_id, from, to). Returns [(rel_id, hop)] ordered by
    (hop, -score of the seed the nearest endpoint came from, rel_id), capped at r_max. A relation's hop is the
    smaller distance of its two endpoints, so relations touching a seed are hop 0. Unreachable ones are dropped."""
    adj: dict[str, list[str]] = defaultdict(list)
    for _, a, b in rels:
        adj[a].append(b)
        adj[b].append(a)
    dist: dict[str, int] = {}
    origin: dict[str, float] = {}
    q: deque[str] = deque()
    for sid, score in sorted(seeds, key=lambda s: (-s[1], s[0])):
        if sid not in dist:
            dist[sid], origin[sid] = 0, score
            q.append(sid)
    while q:
        u = q.popleft()
        for v in adj[u]:
            if v not in dist:
                dist[v], origin[v] = dist[u] + 1, origin[u]
                q.append(v)
    scored = []
    for rid, a, b in rels:
        ends = [x for x in (a, b) if x in dist]
        if not ends:
            continue
        h = min(dist[x] for x in ends)
        best = max(origin[x] for x in ends if dist[x] == h)
        scored.append((h, -best, rid))
    scored.sort()
    return [(rid, h) for h, _, rid in scored[:r_max]]


def _assemble(ordered_pids: list[tuple[str, str]], corpus: dict[str, dict], fill_passages: list[Passage],
              budget: int, trace: dict) -> Context:
    passages, missing = [], 0
    for pid, why in ordered_pids:
        c = corpus.get(pid)
        if c is None:
            missing += 1  # means ingest and corpus disagree; counted, never hidden
            continue
        passages.append(Passage(pid, f"{c['title']}. {c['text']}", 0.0, why))
    trace["missing_pids"] = missing
    trace["graph_passages"] = len(passages)
    ctx = pack(passages + fill_passages, budget)
    ctx.trace = trace
    return ctx


class EntitySeeder:
    """Top-k entities by embedding similarity to the question, from a compact numpy matrix.
    Vectors are L2-normalised, saved as float16 (35.7k x 1536 is about 100 MB) and scored as float32 in memory."""

    def __init__(self, ids: list[str], matrix: np.ndarray, gateway: Any, embedder: Any):
        self.ids, self.matrix, self.gw, self.emb = ids, matrix, gateway, embedder
        self._m32 = matrix.astype(np.float32)

    @staticmethod
    def text_of(e: dict) -> str:
        return f"{e['name']} ({e['type']})"

    @classmethod
    async def build(cls, entities: list[dict], gateway: Any, embedder: Any, path: Path, chunk: int = 512):
        ids = [e["id"] for e in entities]
        texts = [cls.text_of(e) for e in entities]
        key = hashlib.sha256("\n".join([embedder.model, *ids, *texts]).encode()).hexdigest()
        if path.exists():
            z = np.load(path, allow_pickle=False)
            if str(z["key"]) == key:
                return cls(ids, z["matrix"], gateway, embedder)
        mat = None
        for s in range(0, len(texts), chunk):
            vec = np.asarray(await gateway.embed(embedder, texts[s:s + chunk], persist=False), dtype=np.float32)
            vec /= np.where((n := np.linalg.norm(vec, axis=1, keepdims=True)) == 0, 1, n)
            if mat is None:
                mat = np.zeros((len(texts), vec.shape[1]), dtype=np.float16)
            mat[s:s + len(vec)] = vec.astype(np.float16)
        mat = mat if mat is not None else np.zeros((0, 1), dtype=np.float16)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, matrix=mat, key=np.array(key))
        return cls(ids, mat, gateway, embedder)

    async def top(self, question: str, k: int = 20) -> list[tuple[str, float]]:
        q = np.asarray((await self.gw.embed(self.emb, [question]))[0], dtype=np.float32)
        q /= np.linalg.norm(q) or 1.0
        sims = self._m32 @ q
        k = min(k, len(sims))
        idx = np.argpartition(-sims, k - 1)[:k] if k else []
        out = [(self.ids[i], float(sims[i])) for i in idx if sims[i] > 0]
        return sorted(out, key=lambda t: (-t[1], t[0]))


class GraphRetriever:
    """Arm `graph` (fill=None: graph evidence only) or `graph+dense` (fill = a dense ranker for leftover budget)."""

    def __init__(self, graph: Any, corpus: dict[str, dict], *, name: str = "graph", fill: Fill | None = None,
                 seeds: str = "embeddings", seeder: EntitySeeder | None = None, strategy: str = "bfs",
                 depth: int = 3, k: int = 20,
                 r_max: int = 30, evidence_limit: int = 3, evidence_concurrency: int = 8):
        self.graph, self.corpus, self.name, self.fill = graph, corpus, name, fill
        self.seeds, self.seeder, self.strategy, self.depth, self.k = seeds, seeder, strategy, depth, k
        self.r_max, self.evidence_limit = r_max, evidence_limit
        self._sem = asyncio.Semaphore(evidence_concurrency)

    async def _evidence(self, rid: str) -> list[str]:
        async with self._sem:
            page = await self.graph.relations.evidence(rid, limit=self.evidence_limit)
        return [e.source_id for e in page.items]

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        if self.seeder is not None:  # our seeds; SelfGraph only walks the graph from them
            seeds = await self.seeder.top(question, self.k)
            res = (await self.graph.retrieve(entity_ids=[i for i, _ in seeds], strategy=self.strategy,
                                             depth=self.depth, k=self.k, budget_tokens=1)) if seeds else None
        else:
            res = await self.graph.retrieve(question, seeds=self.seeds, strategy=self.strategy, depth=self.depth,
                                            k=self.k, budget_tokens=1)  # we use the subgraph, not the context text
            seeds = [(s.id, s.score) for s in res.seeds]
        rels = {r.id: r for r in res.subgraph.relations if r.is_current} if res is not None else {}
        order = order_relations(seeds, [(r.id, r.from_entity, r.to_entity) for r in rels.values()], self.r_max)
        evid = await asyncio.gather(*[self._evidence(rid) for rid, _ in order])
        ordered: list[tuple[str, str]] = []
        for (rid, hop), pids in zip(order, evid):
            r = rels[rid]
            ordered += [(p, f"hop{hop} {r.from_entity} -{r.type}-> {r.to_entity}") for p in pids]
        trace = {"seeds": [s for s, _ in seeds], "n_relations": len(order), "relations_in_subgraph": len(rels),
                 "no_seeds": not seeds, "fallback": False}
        graph_pids = {p for p, _ in ordered}
        fill_passages: list[Passage] = []
        if self.fill is not None:
            fill_passages = [p for p in await self.fill(question) if p.pid not in graph_pids]
            trace["fallback"] = not graph_pids  # graph found nothing: this context is dense only, flagged
        ctx = _assemble(ordered, self.corpus, fill_passages, budget_tokens, trace)
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx


class PlainStore:
    """Control: the SAME extracted facts (SelfGraph `export_facts()` dict) walked in plain Python.
    Seed rule (TBD in the design, default here): entities whose normalised name or alias occurs in the
    normalised question on word boundaries; longer names score higher."""

    def __init__(self, facts: dict, corpus: dict[str, dict], *, r_max: int = 30, fill: Fill | None = None,
                 name: str = "plain"):
        self.name, self.corpus, self.r_max, self.fill = name, corpus, r_max, fill
        self.rels = {r["id"]: r for r in facts.get("relations", [])}
        self.names: list[tuple[str, str]] = []
        for e in facts.get("entities", []):
            for n in [e.get("name", ""), *e.get("aliases", [])]:
                nn = normalize(n)
                if nn:
                    self.names.append((nn, e["id"]))

    def seeds(self, question: str) -> list[tuple[str, float]]:
        qn, out = normalize(question), {}
        for nn, eid in self.names:
            if re.search(rf"\b{re.escape(nn)}\b", qn):
                out[eid] = max(out.get(eid, 0.0), float(len(nn)))
        return list(out.items())

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        seeds = self.seeds(question)
        order = order_relations(seeds, [(i, r["from_entity"], r["to_entity"]) for i, r in self.rels.items()],
                                self.r_max)
        ordered = []
        for rid, hop in order:
            r = self.rels[rid]
            ordered += [(e["source_id"], f"hop{hop} {r['from_entity']} -{r['type']}-> {r['to_entity']}")
                        for e in r.get("evidence", [])[:3]]
        trace = {"seeds": [s for s, _ in seeds], "n_relations": len(order), "no_seeds": not seeds, "fallback": False}
        fill_passages: list[Passage] = []
        if self.fill is not None:
            graph_pids = {p for p, _ in ordered}
            fill_passages = [p for p in await self.fill(question) if p.pid not in graph_pids]
            trace["fallback"] = not graph_pids
        ctx = _assemble(ordered, self.corpus, fill_passages, budget_tokens, trace)
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx
