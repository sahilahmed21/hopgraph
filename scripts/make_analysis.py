"""Post-hoc analyses of VersionQA-Software, computed by code from recorded data. Nothing here is a benchmark score, a model
call or a judged answer, and no arm was tuned on it.

1. List questions: for each adjacent version pair that has change records, how many of the changes does BM25 return in
   its first 10 passages, and with room for the whole list? A metadata filter and a graph walk return the whole list by
   construction, so this shows what plain text search cannot do, not an edge of the graph over a filter.
2. Scope: among test questions that name a project and a version, how often does an arm's context hold a passage from a
   project or version the question did not name?

Writes bench/analysis-vqs.md and proveit/web/analysis.json."""
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

from rank_bm25 import BM25Okapi

from proveit import vqs
from proveit.analysis import list_recall, scope_violation
from proveit.ingest import load_jsonl

tok = lambda s: re.findall(r"[a-z0-9_.]+", s.lower())
corpus, changes = list(load_jsonl(Path("data_vqs/corpus.jsonl"))), list(load_jsonl(Path("data_vqs/changes.jsonl")))
reg = vqs.registry(corpus)

by_project, pairs = defaultdict(list), defaultdict(lambda: defaultdict(set))
for c in changes:
    by_project[c["project"]].append(c)
    pairs[c["project"]][(c["also"], c["version"])].add(c["pid"])

rows = []
for p, cs in sorted(by_project.items()):
    bm = BM25Okapi([tok(c["text"]) for c in cs])
    pids = [c["pid"] for c in cs]
    r10, rall, sizes = [], [], []
    for (a, b), gold in pairs[p].items():
        if len(gold) < 5:
            continue
        scores = bm.get_scores(tok(f"what changed in {p} between {a} and {b}"))
        ranked = [pids[i] for i in sorted(range(len(cs)), key=lambda i: -scores[i])]
        r10.append(list_recall(ranked, gold, 10)); rall.append(list_recall(ranked, gold, len(gold))); sizes.append(len(gold))
    if sizes:
        mean = lambda xs: sum(xs) / len(xs)
        rows.append({"project": p, "pairs": len(sizes), "mean_changes": round(mean(sizes), 1), "bm25_top10": round(mean(r10), 3), "bm25_room_for_all": round(mean(rall), 3)})
lists = {"rows": rows, "filter": 1.0, "walk": 1.0}

pv = {r["pid"]: (r["project"], vqs.norm_version(r["version"])) for r in corpus}
qs = {q["id"]: q for q in map(json.loads, open("data_vqs/questions.jsonl", encoding="utf8"))}
res = defaultdict(lambda: [0, 0])
db = sqlite3.connect("results/vqs-results.sqlite")
for qid, arm, pj in db.execute("select qid, arm, pids_json from vqs_answers where run_id='vqs-test-1' and error is null"):
    q = qs.get(qid)
    if not q:
        continue
    P, V = vqs.parse_question(q["question"], reg)
    if not P or not V:
        continue
    bad = scope_violation(json.loads(pj) if pj else [], P, V, pv)
    if bad is not None:
        res[arm][0] += 1
        res[arm][1] += bad
scope = {arm: {"questions": n, "wrong_scope_share": round(w / n, 3)} for arm, (n, w) in sorted(res.items())}

Path("proveit/web/analysis.json").write_text(json.dumps({"lists": lists, "scope": scope}, indent=1), encoding="utf-8")
md = ["# VersionQA-Software: two post-hoc analyses", "",
      "Computed by `scripts/make_analysis.py` from recorded data. No model call, no judged answer, no score; nothing was tuned on these.", "",
      "## 1. List questions: what text search returns", "",
      "For each adjacent version pair with at least 5 change records, query BM25 with `what changed in <project> between <a> and <b>` over that project's change records.", "",
      "| Project | Pairs | Mean changes per pair | BM25 top 10 finds | BM25 with room for the whole list finds |", "|---|---|---|---|---|"]
md += [f"| {r['project']} | {r['pairs']} | {r['mean_changes']} | {r['bm25_top10']:.0%} | {r['bm25_room_for_all']:.0%} |" for r in rows]
md += ["", "A metadata filter on project and version pair, and a graph walk over the change records, return 100% of every list by construction.",
       "So this does not show an edge of the graph over a filter (the VersionQA test showed a tie). It shows that nearest-text search alone cannot answer a list question.", "",
       "## 2. Scope: does the context hold a passage from the wrong project or version?", "",
       "Test questions that name a project and a version, scored on the passages each arm put in context (any one wrong-scope passage counts). Loose by design.", "",
       "| Arm | Questions | Context holds a wrong-scope passage |", "|---|---|---|"]
md += [f"| {a} | {v['questions']} | {v['wrong_scope_share']:.1%} |" for a, v in scope.items()]
md += ["", "The graph and filter arms are not at zero. Most are Change Retrieval (e) questions that name one project and one version (checked once by hand on 14 Dec: 24 of 24 for the graph arm). That is consistent with those arms adding the earlier version's passage to show a change, but I have not confirmed it passage by passage.", ""]
Path("bench/analysis-vqs.md").write_text("\n".join(md), encoding="utf-8")
print("\n".join(md))
