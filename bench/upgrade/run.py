"""Run the detector on collected cases. Reads case.json only for repo, shas and changed file names; never check-runs or logs."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from proveit.upgrade import facts, graph, registry, rules, snapshot
from proveit.upgrade.http import Http, Permanent, Refused, Transient

REG_CAP = 150


def predict(http: Http, case: dict, pkg: str, snap_dir: Path) -> dict:
    sp = snap_dir / f"{case['id']}.json"
    try:
        if sp.exists():
            snap = json.loads(sp.read_text(encoding="utf-8"))
        else:
            snap = snapshot.snapshot(http, case["repo"], case["base_sha"], case["head_sha"], case["files"])
            sp.write_text(json.dumps(snap, sort_keys=True), encoding="utf-8")
    except (Permanent, Refused, Transient) as e:
        return {"state": "cannot_determine", "reason": f"snapshot: {type(e).__name__}", "findings": []}
    b, h = snap["base"], snap["head"]
    readable = bool(h["locks"] or b["locks"]) and not h["unreadable"]
    resolved = {n for lk in (h["locks"] or b["locks"]).values() for n in lk["resolved"]}
    stem = pkg.split("/")[-1]
    # declared packages, plus any resolved package named after the bumped one (plugins and configs that peer-depend on it)
    names = sorted(facts.declared(h["manifests"] or b["manifests"]) | {n for n in resolved if stem in n} | {pkg})[:REG_CAP]
    reg = {n: registry.packument(http, n) for n in names}
    g = graph.DictGraph(graph.rows(snap, reg))
    v = rules.evaluate(g, pkg, readable=readable)
    return {"state": v.state, "reason": v.reason,
            "findings": [{"rule": f.rule, "klass": f.klass, "subject": f.subject, "detail": f.detail, "path": list(f.path)} for f in v.findings]}


def main(pkg: str, data: str, split: str | None = None) -> None:
    root = Path(data)
    http = Http(cache_dir=root / "http-cache", token=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
    (root / "snapshots").mkdir(exist_ok=True)
    out = {}
    for d in sorted((root / "cases").iterdir()):
        c = json.loads((d / "case.json").read_text(encoding="utf-8"))
        if split and c["split"] != split:
            continue
        out[c["id"]] = {"repo": c["repo"], **predict(http, c, pkg, root / "snapshots")}
        print(c["repo"], out[c["id"]]["state"], [f["rule"] for f in out[c["id"]]["findings"]], flush=True)
    (root / f"predictions-{split or 'all'}.json").write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
