"""Relatives screening: given a person, list the family the graph links them to, each with the relation, the path and
the source paragraph. Reads HydraDB only (equality lookups, about 4 ms each); no model call, so a query costs nothing.

User text never reaches Cypher: a typed name is matched against an in-memory index of person names built from HydraDB at
startup, and only the matched entity ids (validated by `lit`) are sent. Display and product surface only: the measured
retrieval method (DSGE) is untouched.

Roles come from a fixed table keyed by the extracted relation type and the edge direction (`ROLES`), written from the
relation types present in the graph before looking at any score. Types not in the table are ignored. Whether the
extracted direction is right is measured against 2Wiki's gold triples: `scripts/role_check.py`, `bench/role-check.md`.
"""
from __future__ import annotations

import asyncio
import re
import time
import unicodedata

from .dsge import _NS, Cypher, lit

# etype -> (what `to` is to `from`, what `from` is to `to`) for an edge from --etype--> to.
_P, _C, _S, _B = "parent", "child", "spouse", "sibling"
ROLES: dict[str, tuple[str, str]] = {
    **dict.fromkeys(["SON_OF", "CHILD_OF", "DAUGHTER_OF", "WAS_SON_OF", "IS_SON_OF", "IS_DAUGHTER_OF", "WAS_DAUGHTER_OF",
                     "BORN_TO"], (_P, _C)),
    **dict.fromkeys(["PARENT_OF", "FATHER_OF", "MOTHER_OF", "WAS_FATHER_OF", "HAS_CHILD", "HAS_SON"], (_C, _P)),
    **dict.fromkeys(["MARRIED", "MARRIED_TO", "SPOUSE_OF", "SPOUSE", "WIFE_OF", "HUSBAND_OF", "WAS_WIFE_OF",
                     "WAS_MARRIED_TO"], (_S, _S)),
    **dict.fromkeys(["BROTHER_OF", "SISTER_OF", "SIBLING_OF", "HALF_BROTHER_OF", "OLDER_BROTHER_OF"], (_B, _B)),
    "UNCLE_OF": ("niece or nephew", "uncle or aunt"),
    **dict.fromkeys(["NEPHEW_OF", "NIECE_OF"], ("uncle or aunt", "niece or nephew")),
    **dict.fromkeys(["GRANDFATHER_OF", "GRANDMOTHER_OF"], ("grandchild", "grandparent")),
    **dict.fromkeys(["GRANDCHILD_OF", "GRANDSON_OF", "GRANDDAUGHTER_OF"], ("grandparent", "grandchild")),
    **dict.fromkeys(["FATHER_IN_LAW_OF", "MOTHER_IN_LAW_OF"], ("child-in-law", "parent-in-law")),
    "SON_IN_LAW_OF": ("parent-in-law", "child-in-law"),
    "COUSIN_OF": ("cousin", "cousin"),
    **dict.fromkeys(["STEPMOTHER_OF", "STEPFATHER_OF"], ("stepchild", "stepparent")),
    "DIVORCED": ("former spouse", "former spouse"),
}
# Two-step roles (the relative's role to the first relative, then to the person), written once from kinship terms.
# Where the chain can also mean a half or step relation, the label says so; any other pair is shown as "relative (...)".
COMPOSE = {(_P, _P): "grandparent", (_C, _C): "grandchild", (_S, _P): "parent-in-law", (_C, _S): "child-in-law",
           (_B, _S): "sibling-in-law", (_S, _B): "sibling-in-law", (_P, _B): "uncle or aunt", (_B, _C): "niece or nephew",
           (_P, _C): "sibling or half-sibling", (_C, _P): "co-parent", (_B, _B): "sibling", (_C, _B): "child or stepchild",
           (_B, _P): "parent or stepparent", (_P, _S): "parent or stepparent", (_S, _C): "child or stepchild"}


def role(etype: str, fa: str, person: str) -> str | None:
    """What the other end of the edge is to `person`, or None if the relation type is not a family type."""
    pair = ROLES.get(etype)
    if pair is None:
        return None
    return pair[0] if fa == person else pair[1]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if not unicodedata.combining(c)).lower()).strip()


class Screener:
    def __init__(self, run_cypher: Cypher, namespace: str, people: dict[str, str], corpus: dict[str, dict], *,
                 concurrency: int = 16, timeout: float = 5.0, hop2_people: int = 8, per_person: int = 8):
        if not _NS.match(namespace):
            raise ValueError(f"unsafe namespace: {namespace!r}")
        self._run, self._ns, self.people, self.corpus = run_cypher, namespace, people, corpus  # people: sid -> name
        self._sem, self.timeout, self.hop2_people, self.per_person = asyncio.Semaphore(concurrency), timeout, hop2_people, per_person
        self._by_name: dict[str, list[str]] = {}
        for sid, name in people.items():
            self._by_name.setdefault(norm(name), []).append(sid)

    @classmethod
    async def build(cls, run_cypher: Cypher, namespace: str, corpus: dict[str, dict], **kw) -> "Screener":
        """One query at startup: every person entity in the namespace (about 3 s for 7,800 people)."""
        if not _NS.match(namespace):
            raise ValueError(f"unsafe namespace: {namespace!r}")
        rows = (await run_cypher(f"MATCH (e:Entity) WHERE e.type = 'Person' AND NOT e.ns <> '{namespace}' "
                                 f"RETURN e.sid AS sid, e.name AS name")).rows
        return cls(run_cypher, namespace, {r["sid"]: r["name"] for r in rows if r.get("sid") and r.get("name")}, corpus, **kw)

    def find(self, name: str) -> list[str]:
        return self._by_name.get(norm(name), [])

    def suggest(self, prefix: str, n: int = 8) -> list[dict]:
        p = norm(prefix)
        if len(p) < 2:
            return []
        hits = sorted((k for k in self._by_name if k.startswith(p)), key=lambda k: (len(k), k))[:n]
        return [{"sid": self._by_name[k][0], "name": self.people[self._by_name[k][0]]} for k in hits]

    async def _rows(self, q: str) -> list[dict]:
        async with self._sem:
            return list((await self._run(q)).rows)

    async def _edges(self, sid: str) -> list[dict]:
        """Current family relations touching `sid`; the other end must be a person."""
        rows = await self._rows(f"MATCH (a:Entity)-[r:RELATES]-(b:Entity) WHERE a.sid = {lit(sid)} AND NOT r.ns <> '{self._ns}' "
                                f"RETURN r.sid AS rid, r.etype AS t, r.fa AS fa, r.tb AS tb, r.is_current AS cur, b.sid AS b, b.name AS bn LIMIT 300")
        out, seen = [], set()
        for r in rows:
            rl = role(r["t"], r["fa"], sid)
            if rl is None or r.get("cur") is False or r["b"] == sid or r["b"] not in self.people or (r["b"], rl) in seen:
                continue
            seen.add((r["b"], rl))
            out.append({"rid": r["rid"], "etype": r["t"], "fa": r["fa"], "tb": r["tb"], "other": r["b"], "name": r["bn"], "role": rl})
        return out

    async def _sources(self, rid: str) -> list[dict]:
        rows = await self._rows(f"MATCH (v:Evidence) WHERE v.target_id = {lit(rid)} AND NOT v.ns <> '{self._ns}' RETURN v.source_id AS s LIMIT 3")
        seen: list[str] = []
        for r in rows:
            if r["s"] not in seen:
                seen.append(r["s"])
        return [{"pid": p, "title": self.corpus.get(p, {}).get("title", ""), "text": self.corpus.get(p, {}).get("text", "")} for p in seen]

    def _confirmed(self, e: dict, sources: list[dict]) -> bool:
        """The link is confirmed when one cited paragraph names both ends. An unconfirmed link is often an entity-resolution
        artifact (two people merged into one node), so the page flags it instead of presenting it as a fact."""
        a, b = norm(self.people.get(e["fa"], "")), norm(self.people.get(e["tb"], ""))
        return bool(a and b) and any(a in (t := norm(s["text"])) and b in t for s in sources)

    def _step(self, e: dict) -> dict:
        n = lambda s: self.people.get(s, s)
        return {"from": n(e["fa"]), "type": e["etype"], "to": n(e["tb"])}

    async def screen(self, sid: str) -> dict:
        t = time.perf_counter()
        try:
            res = await asyncio.wait_for(self._screen(sid), self.timeout)
        except Exception:  # noqa: BLE001 - a slow or failed HydraDB read gives an empty result, never a stack trace
            res = {"person": {"sid": sid, "name": self.people.get(sid, sid)}, "relatives": [], "error": "graph read failed"}
        res["ms"] = round((time.perf_counter() - t) * 1000, 1)
        return res

    async def _screen(self, sid: str) -> dict:
        first = (await self._edges(sid))[:12]
        hop2_src = first[: self.hop2_people]
        second = await asyncio.gather(*[self._edges(e["other"]) for e in hop2_src])
        items: list[tuple[dict, dict | None]] = [(e, None) for e in first]
        have = {sid, *(e["other"] for e in first)}
        for via, nxt in zip(hop2_src, second):
            for e2 in nxt[: self.per_person]:
                if e2["other"] not in have:
                    have.add(e2["other"])
                    items.append((e2, via))
        rids = list(dict.fromkeys(r for e, via in items for r in ((e["rid"],) if via is None else (via["rid"], e["rid"]))))
        src = dict(zip(rids, await asyncio.gather(*[self._sources(r) for r in rids])))
        rel = []
        for e, via in items:
            if via is None:
                rel.append({"sid": e["other"], "name": e["name"], "role": e["role"], "hops": 1, "as_extracted": e["etype"],
                            "path": [self._step(e)], "sources": src[e["rid"]], "confirmed": self._confirmed(e, src[e["rid"]])})
            else:
                label = COMPOSE.get((via["role"], e["role"])) or f"relative ({via['role']}'s {e['role']})"
                pids = {s["pid"] for s in src[via["rid"]]}
                rel.append({"sid": e["other"], "name": e["name"], "role": label, "hops": 2, "as_extracted": f"{via['etype']} + {e['etype']}",
                            "path": [self._step(via), self._step(e)], "sources": src[via["rid"]] + [s for s in src[e["rid"]] if s["pid"] not in pids],
                            "confirmed": self._confirmed(via, src[via["rid"]]) and self._confirmed(e, src[e["rid"]])})
        rel.sort(key=lambda r: (r["hops"], not r["confirmed"]))  # direct before two-step, confirmed first; stable otherwise
        return {"person": {"sid": sid, "name": self.people.get(sid, sid)}, "relatives": rel,
                "confirmed": sum(r["confirmed"] for r in rel)}
