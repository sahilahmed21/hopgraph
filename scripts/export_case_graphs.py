"""Export the recorded cases' real case graphs for the homepage graph view.

Each graph is exactly what the pipeline writes to HydraDB (`hydra_graph.relevant` then `to_facts`), rebuilt offline from the
committed snapshots and cached registry responses, then trimmed to the neighbourhood of the finding so it stays readable.
Nothing is invented: every node is an entity in the case graph and every edge is a relation in it.

    python scripts/export_case_graphs.py     # writes proveit/web/case-graphs.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from proveit.upgrade import graph, hydra_graph, pipeline  # noqa: E402
from proveit.upgrade.http import Http  # noqa: E402

DATA = Path("bench/upgrade/data")
CASES = [  # key on the homepage, data directory, case id, bumped package
    ("esjs", "eslint10-fresh", "5ef741b0f1e7", "eslint"),
    ("peer", "eslint10-v3", "02cd9d5d1d57", "eslint"),
    ("gap", "eslint10-v3", "10fc3fa0c945", "eslint"),
]
MAX_NODES = 28


def _offline(*_a, **_k):
    raise RuntimeError("network is blocked: the export must come from the committed snapshots and cached registry responses")


def build(root: str, case_id: str, pkg: str) -> dict:
    base = DATA / root
    case = json.loads((base / "cases" / case_id / "case.json").read_text(encoding="utf-8"))
    out = {"repo": case["repo"], "number": case["number"], "pkg": pkg, "head_sha": case["head_sha"], "url": f"https://github.com/{case['repo']}/pull/{case['number']}"}
    snap = json.loads((base / "snapshots" / f"{case_id}.json").read_text(encoding="utf-8"))
    http = Http(cache_dir=base / "http-cache", opener=_offline, token="offline")
    verdict, _, _ = pipeline.evaluate(http, snap, pkg)
    out["state"], out["reason"] = verdict.state, verdict.reason
    if not pipeline.readable(snap):
        return out | {"nodes": [], "edges": [], "path": [], "totals": {"entities": 0, "relations": 0, "shown": 0}}
    rows = hydra_graph.relevant(graph.rows(snap, pipeline.registry_for(http, snap, pkg), pkg), pkg)
    facts = hydra_graph.to_facts(rows)
    ents = {e["id"]: e for e in facts["entities"]}
    rels = facts["relations"]

    # Which side of the upgrade each package or version is on: the root's DECLARES_* and RESOLVES_* edges become node state.
    side: dict[str, set[str]] = {}
    resolved: dict[str, dict[str, list[str]]] = {}  # package name -> {"base": [versions], "head": [versions]}
    plain = []
    for r in rels:
        if r["from_entity"] == "case:root" and r["type"].split("_")[-1] in ("BASE", "HEAD"):
            end = r["type"].split("_")[-1].lower()
            side.setdefault(r["to_entity"], set()).add(end)
            if r["type"].startswith("RESOLVES_"):
                name, _, ver = ents[r["to_entity"]]["name"].rpartition("@")
                resolved.setdefault(name, {"base": [], "head": []})[end].append(ver)
        elif r["from_entity"] != "case:root":
            plain.append(r)

    path = [list(f.path) for f in verdict.findings]
    focus = [i for p in path[:1] for i in p if i in ents]
    keep = set(focus) | {f"package:{pkg}"}
    near: dict[str, int] = {}
    for r in plain:
        a, b = r["from_entity"], r["to_entity"]
        if a in focus or b in focus:
            for x in (a, b):
                near[x] = near.get(x, 0) + 1
    for i in sorted(near, key=lambda i: (-near[i], i)):
        if len(keep) >= MAX_NODES:
            break
        keep.add(i)
    nodes = []
    for i in sorted(keep):
        if i not in ents:
            continue
        e = ents[i]
        sd = set(side.get(i, set()))
        node = {"id": i, "type": e["type"], "name": e["name"], "focus": i in focus}
        if e["type"] == "Package":
            versions = resolved.get(e["name"], {"base": [], "head": []})
            node["resolved"] = {k: sorted(set(v)) for k, v in versions.items()}
            sd |= {k for k, v in versions.items() if v}
        node["sides"] = sorted(sd) or ["base", "head"]
        nodes.append(node)
    ids = {n["id"] for n in nodes}
    edges = [{"from": r["from_entity"], "to": r["to_entity"], "type": r["type"], "range": (r.get("properties") or {}).get("range")}
             for r in plain if r["from_entity"] in ids and r["to_entity"] in ids]
    first = verdict.findings[0] if verdict.findings else None
    return out | {"nodes": nodes, "edges": edges, "path": focus,
                  "finding": {"rule": first.rule, "subject": first.subject, "detail": first.detail} if first else None,
                  "totals": {"entities": len(ents), "relations": len(rels), "shown": len(nodes)}}


def main() -> None:
    result = {key: build(root, cid, pkg) for key, root, cid, pkg in CASES}
    out = Path("proveit/web/case-graphs.json")
    out.write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")
    for key, g in result.items():
        print(key, g["repo"], g["state"], len(g["nodes"]), "nodes", len(g["edges"]), "edges of", g["totals"])


if __name__ == "__main__":
    main()
