"""Build bench/case-docs-version.json: one recorded VersionQA case in the workbench's case shape.

Rule (fixed before looking): the first question id, sorted, of a Change Retrieval type where `naive` was wrong and `graph`
was right on test run vqs-test-1. The required sources are the retrieved change records whose text states the gold change;
that selection is a reviewer's reading (VersionQA has no source annotation) and is stated in the case note."""
import json
import re
import sqlite3
from pathlib import Path

REV = "6b76a11a2337597adf555c2d953a0432b0d17634"
db = sqlite3.connect("results/vqs-results.sqlite")
rows = {}
for f in ("corpus", "changes"):
    for line in Path(f"data_vqs/{f}.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        rows[r["pid"]] = r
A: dict = {}
for q, arm, t, ok, ans, p in db.execute("SELECT qid,arm,qtype,correct,answer,pids_json FROM vqs_answers WHERE run_id='vqs-test-1'"):
    A.setdefault(q, {})[arm] = (t, ok, ans, json.loads(p))
cands = sorted(q for q, a in A.items() if a["naive"][1] == 0 and a["graph"][1] == 1 and a["graph"][0].startswith("Change"))
qid = cands[0]
qs = {json.loads(x)["id"]: json.loads(x) for x in Path("data_vqs/questions.jsonl").read_text(encoding="utf-8").splitlines()}
q = qs[qid]
gold = [p for p in A[qid]["graph"][3] if p.startswith("chg") and (rows[p]["also"], rows[p]["version"]) == ("7.x", "8.x") and "curve" in rows[p]["text"].lower()]
assert gold and not set(gold) & set(A[qid]["naive"][3])


def source(pid):
    r = rows[pid]
    name = r["family"].split("/", 1)[1]
    if pid.startswith("chg"):
        title, base = f"Change record: {name} {r['also']} to {r['version']}", f"docs/{r['family'].split('/', 1)[1]}"
        path = f"corpus/{r['family']}/{name.split('/')[-1]}_{re.sub(r'[^0-9a-z]', '', r['version'].replace('.x', 'x'))}.md"
    else:
        title = f"{name} documentation, version {r['version']}"
        path = f"corpus/{r['family']}/{name.split('/')[-1]}_{re.sub(r'[^0-9a-z]', '', r['version'].replace('.x', 'x'))}.md"
    return {"title": title, "url": f"https://huggingface.co/datasets/VersionRAG/VersionQA-Software/blob/{REV}/{path}",
            "excerpt": r["text"][:900]}


pids = dict.fromkeys(gold + A[qid]["naive"][3] + A[qid]["graph"][3])
case = {
    "id": "node-tls-ecdhcurve", "qid": qid, "label": "Which Node.js version changed it?", "question": q["question"],
    "note": (f"VersionQA-Software test split. Gold: {q['answer'][:260]} Vector RAG retrieved the option text from versions 4.x to 11.x "
             "but no passage that compares 7.x with 8.x, and answered with the wrong pair. The graph scoped the question to the "
             "Node.js tls document and its change records. The required sources are the retrieved change records for 7.x to 8.x "
             "(a reviewer's reading; the benchmark has no source labels). Picked by rule, not by hand: first of 71 test change "
             "questions that vector RAG got wrong and the graph got right."),
    "gold_pids": gold, "default_source": gold[0], "run_label": "Recorded · VersionQA-Software test · 1,500 tokens",
    "arms": {"dense": {"answer": A[qid]["naive"][2], "pids": A[qid]["naive"][3], "exact_match": False},
             "dsge": {"answer": A[qid]["graph"][2], "pids": A[qid]["graph"][3], "exact_match": False}},
    "sources": {p: source(p) for p in pids},
}
for n, p in enumerate(gold, 1):
    case["sources"][p]["title"] += f" ({n} of {len(gold)})"
Path("bench/case-docs-version.json").write_text(json.dumps(case, indent=1, ensure_ascii=False), encoding="utf-8")
print(qid, gold, len(pids))
