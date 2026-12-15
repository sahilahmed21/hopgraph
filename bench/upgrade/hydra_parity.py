"""python -m bench.upgrade.hydra_parity <pkg> <data_dir> <bolt_uri> <n> [split]
Loads each case graph into HydraDB (namespace case-<id>), reads it back, and checks (1) the two backends answer every rule query
identically and (2) the rules give the same verdict on both. Uses a fresh HydraDB container: HydraDB 0.5.0 cannot write to a reused store.
Stays under the ~1,000-entity budget of the free host by loading only the verdict-preserving slice."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from selfgraph import HydraDBStore, SelfGraph

from proveit.upgrade import graph, hydra_graph, registry, rules
from proveit.upgrade.http import Http


async def main(pkg: str, data: str, uri: str, n: int, split: str) -> None:
    root = Path(data)
    http = Http(cache_dir=root / "http-cache", token=os.environ.get("GITHUB_TOKEN"))
    token = Path("deploy/token.txt").read_text().strip() if os.path.exists("deploy/token.txt") else os.environ["PROVEIT_HYDRA_TOKEN"]
    stem = pkg.split("/")[-1]
    ids = sorted(p.stem for p in (root / "snapshots").glob("*.json"))
    done, mismatches, ents, rels = 0, [], 0, 0
    for cid in ids:
        cj = root / "cases" / cid / "case.json"
        if not cj.exists() or json.loads(cj.read_text(encoding="utf-8"))["split"] != split:
            continue
        snap = json.loads((root / "snapshots" / f"{cid}.json").read_text(encoding="utf-8"))
        locks = snap["head"]["locks"] or snap["base"]["locks"]
        resolved = {x for lk in locks.values() for x in lk["resolved"]}
        reg = {x: registry.packument(http, x) for x in sorted({x for x in resolved if stem in x} | {pkg})[:150]}
        rs = graph.rows(snap, reg, pkg)
        if not rs or not any(r == "RESOLVES_TO" for r, *_ in rs):
            continue
        sg = await SelfGraph(store=HydraDBStore(uri, auth=token), namespace=f"case-{cid}").__aenter__()
        ctrl, hyd = await hydra_graph.build(sg, rs, pkg)
        facts = hydra_graph.to_facts(hydra_graph.relevant(rs, pkg))
        ents += len(facts["entities"]); rels += len(facts["relations"])
        probes = sorted({(n_, v) for r, s, o, a in rs if r in ("PEER_REQUIRES", "REQUIRES_ENGINE") for n_, _, v in [s.rpartition("@")]})
        bad = graph.parity(ctrl, hyd, probes)
        full = rules.evaluate(graph.DictGraph(rs), pkg).state, sorted(f.rule + f.subject for f in rules.evaluate(graph.DictGraph(rs), pkg).findings)
        got = rules.evaluate(hyd, pkg).state, sorted(f.rule + f.subject for f in rules.evaluate(hyd, pkg).findings)
        if bad or full != got:
            mismatches.append({"case": cid, "parity": bad, "full": full, "hydra": got})
        done += 1
        print(cid, "ok" if not (bad or full != got) else "MISMATCH", flush=True)
        if done >= n:
            break
    print(json.dumps({"cases": done, "entities": ents, "relations": rels, "mismatches": mismatches}, indent=1))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5] if len(sys.argv) > 5 else "dev"))
