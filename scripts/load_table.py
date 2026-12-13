"""Retrieval latency per arm for replay runs at different concurrency (`make load`). Replay serves reader answers from
the cache, so the timings are retrieval only: dense in memory, DSGE reading HydraDB.

Usage: python scripts/load_table.py <results.sqlite> <run_id> [<run_id> ...]
"""
import sqlite3
import sys


def q(v, p):
    return v[int(p * (len(v) - 1))]


def main(path, runs):
    db = sqlite3.connect(path)
    out = ["| run | arm | answered | errors | retrieval p50 ms | p95 ms | max ms | mean F1 |", "|---|---|---|---|---|---|---|---|"]
    for run in runs:
        for arm in ("dense", "dsge"):
            rows = list(db.execute("select retr_ms, error, f1 from answers where run_id=? and arm=?", (run, arm)))
            ok = sorted(r[0] for r in rows if not r[1])
            if not ok:
                continue
            f1 = sum(r[2] for r in rows if not r[1]) / len(ok)
            out.append(f"| {run} | {arm} | {len(ok)} | {len(rows) - len(ok)} | {q(ok, .5):.0f} | {q(ok, .95):.0f} | {ok[-1]:.0f} | {f1:.3f} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(main(sys.argv[1], sys.argv[2:]), end="")
