"""Export a run's answers and recompute every score from them offline (no key, no spend).

  python scripts/answers_bundle.py export <results.sqlite> <run_id> <out.json.gz>
  python scripts/answers_bundle.py verify <bundle.json.gz> <data_dir> [reference_arm]

`verify` re-scores each stored answer against the gold in <data_dir>/questions.jsonl (rebuild it with
`proveit data2wiki`, hashes in manifest.json), checks EM, F1, recall and all-gold equal the stored values, and prints
the per-arm means and the paired 95% bootstrap intervals against the reference arm. It cannot re-run retrieval or the
reader; those are fixed by the stored passage ids and answers.
"""
import gzip
import json
import sqlite3
import sys
from pathlib import Path
from statistics import mean

from proveit.metrics import em, evidence, f1, paired_bootstrap

COLS = ["qid", "arm", "pids_json", "answer", "em", "f1", "recall", "all_gold", "tokens", "retr_ms", "e2e_ms",
        "cost_usd", "error"]


def export(db: str, run_id: str, out: str) -> None:
    rows = sqlite3.connect(db).execute(f"SELECT {','.join(COLS)} FROM answers WHERE run_id=? ORDER BY qid, arm",
                                       (run_id,)).fetchall()
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump({"run_id": run_id, "columns": COLS, "rows": rows}, f, ensure_ascii=False)
    print(f"{len(rows)} rows -> {out}")


def verify(bundle: str, data: str, ref: str | None) -> None:
    b = json.load(gzip.open(bundle, "rt", encoding="utf-8"))
    qs = {q["id"]: q for q in (json.loads(l) for l in open(Path(data) / "questions.jsonl", encoding="utf-8"))}
    by: dict[str, dict[str, dict]] = {}
    for r in b["rows"]:
        d = dict(zip(b["columns"], r))
        by.setdefault(d["arm"], {})[d["qid"]] = d
    arms = sorted(by, key=lambda a: (a != (ref or "dense"), a))
    ok = set.intersection(*[{q for q, d in by[a].items() if d["error"] is None} for a in arms])
    bad = 0
    for a in arms:
        for q in sorted(ok):
            d, g = by[a][q], qs[q]
            rec, allg = evidence(json.loads(d["pids_json"]), g["gold_pids"])
            if (em(d["answer"], g["aliases"]), f1(d["answer"], g["aliases"]), rec, allg) != (d["em"], d["f1"], d["recall"], d["all_gold"]):
                bad += 1
    print(f"run {b['run_id']}: {len(ok)} paired questions, {bad} rescoring mismatches")
    for a in arms:
        print(f"  {a:12s} F1 {mean(by[a][q]['f1'] for q in sorted(ok)):.3f}  all-gold {mean(by[a][q]['all_gold'] for q in sorted(ok)):.3f}"
              f"  $/q {mean(by[a][q]['cost_usd'] for q in sorted(ok)):.5f}  retr p50-ish {sorted(by[a][q]['retr_ms'] for q in ok)[len(ok) // 2]:.0f} ms")
    r0 = ref or arms[0]
    for a in arms:
        if a != r0:
            for m in ("f1", "all_gold"):
                p = paired_bootstrap([float(by[a][q][m]) for q in sorted(ok)], [float(by[r0][q][m]) for q in sorted(ok)])
                print(f"  {a} minus {r0} {m}: {p['diff']:+.3f} [{p['lo']:+.3f}, {p['hi']:+.3f}]")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "export":
        export(*sys.argv[2:5])
    elif len(sys.argv) >= 4 and sys.argv[1] == "verify":
        verify(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    else:
        sys.exit(__doc__)
