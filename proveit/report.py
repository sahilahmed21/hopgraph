"""C5 report: per-arm table, per-hop split, paired comparison against a reference arm.

A question that has an error row (or no row) in ANY arm is excluded from ALL arms, so every number is
paired and comparable. The excluded count is printed.
"""
from __future__ import annotations

import sqlite3
from statistics import mean

from .metrics import mcnemar_exact, paired_bootstrap, percentile


def load(db: sqlite3.Connection, run_id: str, arms: list[str], hops: dict[str, int]) -> tuple[dict, int]:
    rows = db.execute("SELECT qid, arm, em, f1, recall, all_gold, tokens, retr_ms, e2e_ms, cost_usd, error "
                      "FROM answers WHERE run_id=?", (run_id,)).fetchall()
    by_q: dict[str, dict] = {}
    for qid, arm, *rest in rows:
        by_q.setdefault(qid, {})[arm] = rest
    ok = {q: a for q, a in by_q.items() if all(x in a and a[x][-1] is None for x in arms)}
    return ok, len(set(hops) | set(by_q)) - len(ok)


def _fmt(x: float, p: int = 3) -> str:
    return f"{x:.{p}f}"


def build_report(db: sqlite3.Connection, run_id: str, arms: list[str], hops: dict[str, int], reference: str) -> str:
    ok, excluded = load(db, run_id, arms, hops)
    qids = sorted(ok)
    if not qids:
        return f"# Run {run_id}\n\nNo complete paired questions.\n"
    col = {"em": 0, "f1": 1, "recall": 2, "all_gold": 3, "tokens": 4, "retr_ms": 5, "e2e_ms": 6, "cost": 7}
    g = lambda arm, c: [ok[q][arm][col[c]] for q in qids]  # noqa: E731
    out = [f"# Run {run_id}", "", f"Paired questions: {len(qids)} (excluded for errors or gaps: {excluded}). "
           "Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; "
           "use a fresh run for latency claims.", "",
           "| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for a in arms:
        out.append(f"| {a} | {_fmt(mean(g(a, 'em')))} | {_fmt(mean(g(a, 'f1')))} | {_fmt(mean(g(a, 'recall')))} | "
                   f"{_fmt(mean(g(a, 'all_gold')))} | {mean(g(a, 'tokens')):.0f} | "
                   f"{percentile(g(a, 'retr_ms'), .5):.1f} | {percentile(g(a, 'e2e_ms'), .5):.0f} | "
                   f"{percentile(g(a, 'e2e_ms'), .95):.0f} | {mean(g(a, 'cost')):.5f} |")
    out += ["", f"## Paired vs `{reference}` (positive = arm better)", "",
            "| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |", "|---|---|---|---|"]
    for a in arms:
        if a == reference:
            continue
        b = paired_bootstrap(g(a, "f1"), g(reference, "f1"))
        ag = paired_bootstrap([float(x) for x in g(a, "all_gold")], [float(x) for x in g(reference, "all_gold")])
        m = mcnemar_exact(g(a, "em"), g(reference, "em"))
        out.append(f"| {a} | {b['diff']:+.3f} [{b['lo']:+.3f}, {b['hi']:+.3f}] | {m['only_a']} / {m['only_b']} "
                   f"(p={m['p']:.3f}) | {ag['diff']:+.3f} [{ag['lo']:+.3f}, {ag['hi']:+.3f}] |")
    out += ["", "## By hop count", "", "| hops | n | " + " | ".join(f"{a} F1 / all-gold" for a in arms) + " |",
            "|---|---|" + "---|" * len(arms)]
    for h in sorted({hops[q] for q in qids}):
        sub = [q for q in qids if hops[q] == h]
        cells = [f"{mean(ok[q][a][1] for q in sub):.3f} / {mean(ok[q][a][3] for q in sub):.3f}" for a in arms]
        out.append(f"| {h} | {len(sub)} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"
