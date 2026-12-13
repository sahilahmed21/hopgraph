"""Evidence chain for the demo: HydraDB's native `algo.MSpaths` over SelfGraph's Entity/RELATES graph.

Display only. It runs after DSGE has ranked and packed the passages, and never changes the ranking, the answer or any
reported number. It finds the entities shared by two or more packed passages (the "connectors"), then asks HydraDB in one
call for the shortest relation paths from each connector to the other entities those passages mention.

`MSpaths` selects nodes by `sid` across every namespace (USING-HYDRADB.md), so each path is kept only if all of its
nodes and relations carry our namespace. Any failure or timeout returns [] (no chain shown), never an error.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from typing import Any

from .dsge import _NS, Cypher, GraphIndex, lit


def endpoints(ments: dict[str, list[str]], pids: list[str], n_src: int, n_tgt: int) -> tuple[list[str], list[str]]:
    """(sources, targets). Entities are ranked by how many packed passages mention them (ties: first mention order).
    Sources are the connectors (mentioned by 2+ passages); targets are the top entities overall, sources included."""
    count: Counter[str] = Counter()
    order: dict[str, int] = {}
    for p in pids:
        for e in ments.get(p, []):
            count[e] += 1
            order.setdefault(e, len(order))
    ranked = sorted(count, key=lambda e: (-count[e], order[e]))
    return [e for e in ranked if count[e] >= 2][:n_src], ranked[:n_tgt]


def parse(rows: list[dict], ns: str) -> list[dict]:
    """MSpaths rows -> [{nodes: [{sid, name, type}], rels: [{type, from, to}]}], own namespace only, current relations
    only, duplicates dropped."""
    out, seen = [], set()
    for r in rows:
        path = r.get("path") or {}
        nodes, rels = path.get("nodes") or [], path.get("relationships") or []
        if not nodes or not rels:
            continue
        if any(n.get("ns") != ns for n in nodes) or any(x.get("ns") != ns or x.get("is_current") is False for x in rels):
            continue
        key = tuple(n.get("sid") for n in nodes)
        if key in seen or key[::-1] in seen:
            continue
        seen.add(key)
        out.append({"nodes": [{"sid": n.get("sid"), "name": n.get("name") or n.get("sid"), "type": n.get("type", "")} for n in nodes],
                    "rels": [{"type": x.get("etype", ""), "from": x.get("fa"), "to": x.get("tb")} for x in rels]})
    return out


def rank(paths: list[dict], question: str) -> list[dict]:
    """Display order: paths naming more entities from the question first, then shorter paths; stable otherwise."""
    q = question.casefold()
    hit = lambda name: bool(name) and re.search(r"(?<!\w)" + re.escape(name.casefold()) + r"(?!\w)", q) is not None
    return sorted(paths, key=lambda p: (-sum(hit(n["name"]) for n in p["nodes"]), len(p["rels"])))


class ChainExplainer:
    def __init__(self, run_cypher: Cypher, index: GraphIndex, namespace: str, *, max_sources: int = 6,
                 max_targets: int = 24, max_len: int = 2, timeout: float = 2.0, limit: int = 200):
        if not _NS.match(namespace):
            raise ValueError(f"unsafe namespace: {namespace!r}")
        self._run, self._index, self._ns = run_cypher, index, namespace
        self.max_sources, self.max_targets = max_sources, max_targets
        self.max_len, self.timeout, self.limit = int(max_len), timeout, int(limit)

    def query(self, src: list[str], tgt: list[str]) -> str:
        s, t = ",".join(lit(e) for e in src), ",".join(lit(e) for e in tgt)  # lit validates and escapes every id
        return (f"CALL algo.MSpaths({{sourceLabel: 'Entity', sourceProperty: 'sid', sourceValues: [{s}], "
                f"targetValues: [{t}], relTypes: ['RELATES'], relDirection: 'both', maxLen: {self.max_len}, "
                f"pathCount: 1, pairwise: true, resultLimit: {self.limit}}}) YIELD path RETURN path")

    async def explain(self, pids: list[str], question: str = "") -> dict[str, Any]:
        t = time.perf_counter()
        try:
            async def go() -> tuple[list[str], list[dict]]:
                ments = await self._index.mentions(pids)
                src, tgt = endpoints(ments, pids, self.max_sources, self.max_targets)
                if not src or len(tgt) < 2:
                    return src, []
                return src, rank(parse(list((await self._run(self.query(src, tgt))).rows), self._ns), question)

            eids, paths = await asyncio.wait_for(go(), self.timeout)
        except Exception:  # noqa: BLE001 - display only: a failed chain must never fail the answer
            eids, paths = [], []
        return {"entities": eids, "paths": paths, "ms": round((time.perf_counter() - t) * 1000, 1)}
