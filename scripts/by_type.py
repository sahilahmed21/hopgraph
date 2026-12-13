"""Per question type: graph arm vs dense in one run. Post-hoc slice (chosen after w2-eval-1, checked on w3-eval-2);
it is analysis, not a tuned result. Types are 2Wiki's own labels; "family wording" is a fixed regex on the question.

Usage (repo root, PYTHONPATH=.):
  python scripts/by_type.py <results.sqlite> <run_id> <questions.jsonl> <graph_arm>
Line 1 names the arm; the rest is arm-agnostic, so CI can diff a dsge-dict replay against the dsge report.
"""
import json
import re
import sqlite3
import sys

from proveit.metrics import paired_bootstrap

FAMILY = re.compile(r"\b(father|mother|son|daughter|husband|wife|spouse|brother|sister|grandfather|grandmother|grandson|"
                    r"granddaughter|father-in-law|mother-in-law|uncle|aunt|child|sibling|stepmother|stepfather)\b", re.I)


def main(path, run, questions, arm):
    qs = {q["id"]: q for q in map(json.loads, open(questions, encoding="utf-8")) if q.get("split", "eval") == "eval"}
    db = sqlite3.connect(path)
    got: dict[str, dict] = {}
    for qid, a, f1, ag, err in db.execute("select qid, arm, f1, all_gold, error from answers where run_id=? and arm in (?, 'dense')",
                                          (run, arm)):
        if not err and qid in qs:
            got.setdefault(qid, {})["g" if a == arm else "d"] = (f1, ag)
    paired = {q: v for q, v in got.items() if len(v) == 2}
    if not paired:
        raise SystemExit("no paired questions")
    groups: dict[str, list] = {"all": list(paired.values())}
    for q, v in paired.items():
        groups.setdefault(qs[q]["type"], []).append(v)
        groups.setdefault("family wording" if FAMILY.search(qs[q]["question"]) else "other wording", []).append(v)
    out = [f"# `{run}`: graph arm `{arm}` vs dense, by question type", "",
           f"Paired questions: {len(paired)}. Post-hoc slices; 95% paired bootstrap CI.", "",
           "| slice | n | all sources found, dense -> graph | diff [95% CI] | F1, dense -> graph | diff [95% CI] |",
           "|---|---|---|---|---|---|"]
    order = ["all", "compositional", "inference", "comparison", "bridge_comparison", "family wording", "other wording"]
    for name in order + sorted(set(groups) - set(order)):
        v = groups.get(name)
        if not v:
            continue
        mean = lambda i, k: sum(x[k][i] for x in v) / len(v)
        ag = paired_bootstrap([x["g"][1] for x in v], [x["d"][1] for x in v])
        f = paired_bootstrap([x["g"][0] for x in v], [x["d"][0] for x in v])
        out.append(f"| {name} | {len(v)} | {mean(1, 'd'):.3f} -> {mean(1, 'g'):.3f} | {ag['diff']:+.3f} [{ag['lo']:+.3f}, {ag['hi']:+.3f}] "
                   f"| {mean(0, 'd'):.3f} -> {mean(0, 'g'):.3f} | {f['diff']:+.3f} [{f['lo']:+.3f}, {f['hi']:+.3f}] |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(main(*sys.argv[1:5]), end="")
