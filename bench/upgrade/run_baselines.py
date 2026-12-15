"""python -m bench.upgrade.run_baselines <pkg> <data_dir> <notes.md> <split> <cap_usd>
Runs flag_major and the two LLM arms over cases whose snapshot already exists. Credentials come from PROVEIT_AZURE_* only."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from bench.upgrade import baselines
from proveit.gateway import make_provider
from proveit.upgrade import facts, registry
from proveit.upgrade.http import Http

ARMS = os.environ.get("ARMS", "llm_notes,llm_notes_reg").split(",")  # test run: only the stronger control, to stay inside the approved spend
DEPLOYMENT = os.environ.get("PROVEIT_READER", "azure:gpt-5.4-mini-assistant-dev")


def main(pkg: str, data: str, notes_path: str, split: str, cap: float) -> None:
    root = Path(data)
    notes = Path(notes_path).read_text(encoding="utf-8")
    provider = make_provider(DEPLOYMENT)
    http = Http(cache_dir=root / "http-cache", token=os.environ.get("GITHUB_TOKEN"))
    cache = root / "llm-cache"
    cache.mkdir(exist_ok=True)
    ledger = {"usd": 0.0, "calls": 0}
    stem = pkg.split("/")[-1]
    from bench.upgrade.label import label_dir
    gold = {i for i, v in label_dir(root / "cases").items() if v["gold"]}  # only cases that will be scored cost tokens
    out = {"flag_major": {}, "llm_notes": {}, "llm_notes_reg": {}}
    for d in sorted((root / "cases").iterdir()):
        if not (d / "case.json").exists():
            continue
        c = json.loads((d / "case.json").read_text(encoding="utf-8"))
        sp = root / "snapshots" / f"{c['id']}.json"
        if split not in ("all", c["split"]) or not sp.exists() or c["id"] not in gold:
            continue
        snap = json.loads(sp.read_text(encoding="utf-8"))
        resolved = {n for lk in (snap["head"]["locks"] or snap["base"]["locks"]).values() for n in lk["resolved"]}
        reg = {n: registry.packument(http, n) for n in sorted({n for n in resolved if stem in n} | {pkg})[:150]}
        out["flag_major"][c["id"]] = {"repo": c["repo"], **baselines.flag_major(c)}
        if "llm_notes" in ARMS:
            out["llm_notes"][c["id"]] = {"repo": c["repo"], **baselines.llm(provider, notes, snap, pkg, None, cache, ledger, cap)}
        out["llm_notes_reg"][c["id"]] = {"repo": c["repo"], **baselines.llm(provider, notes, snap, pkg, reg, cache, ledger, cap)}
        print(c["repo"], round(ledger["usd"], 3), flush=True)
    for arm, preds in out.items():
        if not preds:
            continue
        (root / f"predictions-{arm}-{split}.json").write_text(json.dumps(preds, indent=1, sort_keys=True), encoding="utf-8")
    print("spend_usd_metered", round(ledger["usd"], 3), "calls", ledger["calls"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]))
