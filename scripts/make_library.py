"""Build proveit/web/library.json: recorded VersionQA test questions for the product page.

Rule (fixed before looking): per question type, 20 questions drawn with random.Random(0) from the test run `vqs-test-1`,
one per distinct question text, with no filter on the outcome, so the library shows wins, ties and losses at their real rate.
Each case keeps what each arm retrieved (project, document, version) and answered, and the reference answer and verdicts."""
import json
import random
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

from proveit import vqs
from proveit.ingest import load_jsonl

REV = "6b76a11a2337597adf555c2d953a0432b0d17634"
rows = {r["pid"]: r for f in ("corpus", "changes") for r in load_jsonl(Path(f"data_vqs/{f}.jsonl"))}
reg = vqs.registry([r for r in rows.values() if not r["pid"].startswith("chg")])
qs = {q["id"]: q for q in load_jsonl(Path("data_vqs/questions.jsonl"))}
db = sqlite3.connect("results/vqs-results.sqlite")
A: dict = defaultdict(dict)
for qid, arm, correct, ans, p in db.execute("SELECT qid,arm,correct,answer,pids_json FROM vqs_answers WHERE run_id='vqs-test-1' AND error IS NULL"):
    A[qid][arm] = (correct, ans, json.loads(p))
seen, by_type = set(), defaultdict(list)
for qid in sorted(A):
    q = qs[qid]
    if {"naive", "vfilter", "graph"} <= A[qid].keys() and q["question"] not in seen:
        seen.add(q["question"])
        by_type[q["type"]].append(qid)
rnd = random.Random(0)


def path(r):
    name = r["family"].split("/", 1)[1]
    ver = f"{r['also']} to {r['version']}" if r["pid"].startswith("chg") else r["version"]
    kind = "change record" if r["pid"].startswith("chg") else ("release notes" if r["family"].startswith("changelog") else "docs")
    return {"project": r["project"], "document": name, "version": ver, "kind": kind}


def passages(pids):
    out = []
    for p in pids[:6]:
        if p.startswith("registry:"):
            proj = p.split(":", 1)[1]
            out.append({"project": proj, "document": "version list", "version": "all", "kind": "version registry",
                        "text": vqs.registry_text(proj, reg[proj])[:420], "url": None})
            continue
        r = rows[p]
        out.append({**path(r), "text": r["text"][:420], "url": "https://huggingface.co/datasets/VersionRAG/VersionQA-Software/blob/"
                    + f"{REV}/corpus/{r['family']}/{r['family'].split('/')[-1]}_{re.sub(r'[^0-9a-z]', '', r['version'].replace('.x', 'x'))}.md"
                    if not p.startswith("chg") else None})
    return out


cases = []
for t in sorted(by_type):
    for qid in sorted(rnd.sample(by_type[t], min(20, len(by_type[t])))):
        q = qs[qid]
        projects, versions = vqs.parse_question(q["question"], reg)
        n, g, f = A[qid]["naive"], A[qid]["graph"], A[qid]["vfilter"]
        outcome = ("both right" if n[0] and g[0] else "graph right, vector wrong" if g[0] else "vector right, graph wrong" if n[0] else "both wrong")
        cases.append({"id": qid, "type": t, "question": q["question"], "reference": q["answer"], "outcome": outcome,
                      "scope": {"projects": sorted(projects), "versions": sorted(versions)},
                      "vector": {"answer": n[1], "correct": bool(n[0]), "sources": passages(n[2])},
                      "filter": {"answer": f[1], "correct": bool(f[0]), "sources": passages(f[2])},
                      "graph": {"answer": g[1], "correct": bool(g[0]), "sources": passages(g[2])}})
out = {"rule": __doc__.split("\n")[2], "run": "vqs-test-1", "cases": cases}
Path("proveit/web/library.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
from collections import Counter
print(len(cases), Counter(c["outcome"] for c in cases), Path("proveit/web/library.json").stat().st_size // 1024, "KB")
