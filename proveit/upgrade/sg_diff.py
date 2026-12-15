"""The live check's base-to-head diff, computed by SelfGraph's own versioning.

The case's resolved and declared packages are written twice into one SelfGraph source on its embedded SQLite store (no server,
no model call): first the base commit, then the head commit with `replace_source=True`. `diff()` then lists the relations the
upgrade retired and added. The rules still run on the dict control; this is a second, independent reading of the same case.
`confirms` names each imported package whose resolution SelfGraph retired without a replacement, the R1 evidence in graph form."""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from .hydra_graph import relevant


def _facts(rs: list[tuple], side: str) -> dict:
    ents = {"case:root": {"id": "case:root", "type": "Case", "name": "root"}}
    rels = []
    for r, s, o, _ in rs:
        if s != side:
            continue
        if r == "RESOLVES_TO":
            kind, typ, rel = "packageversion", "PackageVersion", "RESOLVES"
        elif r == "DECLARES":
            kind, typ, rel = "package", "Package", "DECLARES"
        else:
            continue
        eid = f"{kind}:{o}"
        ents[eid] = {"id": eid, "type": typ, "name": o}
        rels.append({"from_entity": "case:root", "to_entity": eid, "type": rel})
    return {"entities": list(ents.values()), "relations": rels}


async def diff(rs: list[tuple], pkg: str) -> dict:
    from selfgraph import SQLiteStore, SelfGraph

    sliced = relevant(rs, pkg)
    with tempfile.TemporaryDirectory() as d:
        async with SelfGraph(store=SQLiteStore(str(Path(d) / "g.db")), namespace="case") as g:
            for side, day in (("base", "2020-01-01"), ("head", "2020-01-02")):
                await g.insert.text(side, source_id="case", facts=_facts(sliced, side), replace_source=True, event_time=day)
            gd = await g.diff("1970-01-01")  # known-time window from the epoch: every write

    def targets(rels):  # SelfGraph lowercases ids; npm names are lowercase, so the part after the type slug is the name@version
        return {x.to_entity.split(":", 1)[1] for x in rels if x.type == "RESOLVES"}

    was = targets(gd.relations_retired)
    now = targets(gd.relations_added) - was  # the window also lists the base writes as added; what is still live is added minus retired
    now_names = {v.rpartition("@")[0] for v in now}
    gone = sorted(v for v in was if v.rpartition("@")[0] not in now_names)  # retired and not replaced by another version
    imported = {o.lower() for r, _, o, _ in sliced if r == "IMPORTS"}
    return {
        "store": "selfgraph-sqlite",
        "retired": gone,
        "added": sorted(now)[:8], "added_total": len(now),  # a lockfile bump can add hundreds; the page needs the count and a sample
        "confirms": sorted({v.rpartition("@")[0] for v in gone} & imported),
    }


def run(rs: list[tuple], pkg: str) -> dict | None:
    """Blocking wrapper for the worker thread; None means SelfGraph was unavailable, never a failed check."""
    try:
        return asyncio.run(diff(rs, pkg))
    except Exception:  # noqa: BLE001 - the verdict does not depend on this reading
        return None
