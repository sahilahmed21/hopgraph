"""Paired comparison of one arm in one run against one arm in another run (same questions), e.g. DSGE at a 1,000-token
budget vs dense at 3,000 (bench/prereg-w2-confirm.md, H4). Same statistics as the eval report: paired bootstrap 95% CI
for F1 and all-gold, exact McNemar on EM. Questions with an error in either row are dropped and counted.

Usage (repo root, PYTHONPATH=. or package installed):
  python scripts/cross_run.py <results.sqlite> <run_a> <arm_a> <run_b> <arm_b>
"""
import sqlite3
import sys

from proveit.metrics import mcnemar_exact, paired_bootstrap


def rows(db, run, arm):
    return {q: (em, f1, ag, tok) for q, em, f1, ag, tok, err in db.execute(
        "select qid, em, f1, all_gold, tokens, error from answers where run_id=? and arm=?", (run, arm)) if not err}


def main(path, ra, aa, rb, ab):
    db = sqlite3.connect(path)
    a, b = rows(db, ra, aa), rows(db, rb, ab)
    qs = sorted(set(a) & set(b))
    if not qs:
        raise SystemExit("no paired questions")
    col = lambda d, i: [d[q][i] for q in qs]
    f, g, m = paired_bootstrap(col(a, 1), col(b, 1)), paired_bootstrap(col(a, 2), col(b, 2)), mcnemar_exact(col(a, 0), col(b, 0))
    mean = lambda xs: sum(xs) / len(xs)
    return "\n".join([
        f"# `{ra}`/{aa} vs `{rb}`/{ab}", "",
        f"Paired questions: {len(qs)} (dropped for an error in either row: {len(set(a) ^ set(b))}).", "",
        "| arm | mean context tokens | EM | F1 | all-gold |", "|---|---|---|---|---|",
        f"| {ra} / {aa} | {mean(col(a, 3)):.0f} | {mean(col(a, 0)):.3f} | {mean(col(a, 1)):.3f} | {mean(col(a, 2)):.3f} |",
        f"| {rb} / {ab} | {mean(col(b, 3)):.0f} | {mean(col(b, 0)):.3f} | {mean(col(b, 1)):.3f} | {mean(col(b, 2)):.3f} |", "",
        f"Difference (first minus second): F1 {f['diff']:+.3f} [{f['lo']:+.3f}, {f['hi']:+.3f}]; all-gold {g['diff']:+.3f} "
        f"[{g['lo']:+.3f}, {g['hi']:+.3f}]; EM only-first {m['only_a']} / only-second {m['only_b']} (McNemar p={m['p']:.3f}).", ""])


if __name__ == "__main__":
    print(main(*sys.argv[1:6]))
