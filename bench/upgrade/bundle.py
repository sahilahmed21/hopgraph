"""Replay bundle: everything the detector read, frozen, so scores can be recomputed offline.
  python -m bench.upgrade.bundle build <pkg> <data_dir>     # needs the snapshots and the HTTP cache the run used
  python -m bench.upgrade.bundle verify <pkg> <data_dir>    # offline: rules + labeler + scorer over the bundle, compared with the committed files
`bundle.json.gz` holds, per case: the Snapshot and the registry facts the rules could read (trimmed to resolved versions)."""
from __future__ import annotations

import gzip
import json
import os
import sys
from pathlib import Path

from proveit.upgrade import graph, registry, rules
from proveit.upgrade.http import Http


def _resolved(snap: dict) -> dict[str, set]:
    out: dict[str, set] = {}
    for locks in (snap["base"]["locks"], snap["head"]["locks"]):
        for lk in locks.values():
            for k, vs in lk["resolved"].items():
                out.setdefault(k, set()).update(vs)
    return out


def trim(reg: dict, pkg: str, snap: dict) -> dict:
    res = _resolved(snap)
    out = {}
    for name, vers in reg.items():
        keep = {v: (m if (name != pkg and v in res.get(name, ())) else {"peer": {}, "engines": m["engines"] if name == pkg else {}, "deps": {}, "bin": False}) for v, m in vers.items()
                                   if name == pkg or v in res.get(name, ())}
        out[name] = keep
    return out


def build(pkg: str, root: Path) -> None:
    http = Http(cache_dir=root / "http-cache", token=os.environ.get("GITHUB_TOKEN"))
    stem = pkg.split("/")[-1]
    cases = {}
    for sp in sorted((root / "snapshots").glob("*.json")):
        snap = json.loads(sp.read_text(encoding="utf-8"))
        locks = snap["head"]["locks"] or snap["base"]["locks"]
        names = sorted({n for lk in locks.values() for n in lk["resolved"] if stem in n} | {pkg})[:150]
        reg = {n: registry.packument(http, n) for n in names}
        cases[sp.stem] = {"snapshot": snap, "registry": trim(reg, pkg, snap)}
    with gzip.open(root / "bundle.json.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(cases, f, sort_keys=True, separators=(",", ":"))
    print("bundled", len(cases), "cases,", round((root / "bundle.json.gz").stat().st_size / 1e6, 1), "MB")


def verdict(pkg: str, entry: dict, rule_v: int = 2) -> dict:
    snap, reg = entry["snapshot"], entry["registry"]
    b, h = snap["base"], snap["head"]
    readable = bool(b["locks"] and (h["locks"] or h["manifests"])) and not h["unreadable"]
    v = rules.evaluate(graph.DictGraph(graph.rows(snap, reg, pkg, rule_v)), pkg, readable=readable)
    return {"state": v.state, "findings": sorted((f.rule, f.subject) for f in v.findings)}


def verify(pkg: str, root: Path, rule_v: int = 2) -> int:
    from bench.upgrade.label import label_dir
    from bench.upgrade.score import score
    with gzip.open(root / "bundle.json.gz", "rt", encoding="utf-8") as f:
        cases = json.load(f)
    labels = label_dir(root / "cases")
    bad = 0
    fresh = (root / "predictions-all.json").exists() and not (root / "predictions-test.json").exists()  # the second round is one set, scored as "all"
    for split in (("all",) if fresh else ("dev", "test")):  # v1 = the frozen detector scored once on test; v2 = current code (dev-derived peer rule)
        name = f"predictions-{split}.json" if (rule_v == 1 or fresh) else f"predictions-detector_v2-{split}.json"
        committed = json.loads((root / name).read_text(encoding="utf-8"))
        preds = {}
        for cid, p in committed.items():
            if cid not in cases:
                continue
            mine = verdict(pkg, cases[cid], rule_v)
            theirs = {"state": p["state"], "findings": sorted((x["rule"], x["subject"]) for x in p["findings"])}
            if mine != theirs:
                bad += 1
                print("DIFF", split, cid, mine["state"], theirs["state"])
            preds[cid] = {"state": mine["state"], "findings": [{"klass": r} for r, _ in mine["findings"]]}
        s = score({i: {**committed[i], "state": preds[i]["state"]} for i in preds}, labels, None if split == "all" else split)
        print(split, "n", s["n"], "recall", s["recall"][2], "fpr", s["false_positive_rate"][2], "precision", s["precision"][2], "abstained", s["abstained"])
    print("verify:", "OK, predictions reproduce offline" if not bad else f"{bad} predictions differ")
    return 1 if bad else 0


if __name__ == "__main__":
    cmd, pkg, root = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    sys.exit(build(pkg, root) or 0 if cmd == "build" else verify(pkg, root, 1 if "v1" in sys.argv[4:] else 2))
