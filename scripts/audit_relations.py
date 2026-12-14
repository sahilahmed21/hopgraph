"""Audit: how many corpus rows of one project state a version of another project (cross-project relations)?

Reads data_vqs/corpus.jsonl only. No model call, no network. Output goes to bench/audit-relations.md.
Counts mentions of another project followed within 30 characters by a dotted number, per (source, target) pair."""
import collections
import json
import re
import sys
from pathlib import Path

from proveit import vqs

rows = [json.loads(line) for line in Path("data_vqs/corpus.jsonl").read_text(encoding="utf-8").splitlines()]
cnt, versions, example = collections.Counter(), collections.defaultdict(set), {}
for r in rows:
    text = r["text"]
    for target, pattern in vqs.PROJECT_RX.items():
        if target == r["project"]:
            continue
        for m in re.finditer(pattern, text.lower()):
            if re.search(r"\d+\.\d+", text[m.end():m.end() + 30]):
                key = (r["project"], target)
                cnt[key] += 1
                versions[key].add(r["version"])
                example.setdefault(key, text[max(0, m.start() - 50):m.end() + 50].replace("\n", " "))
out = ["# Audit: cross-project version statements in the VersionQA-Software corpus", "",
       "`scripts/audit_relations.py`, from `data_vqs/corpus.jsonl`. A hit is a row of project A that names project B and a "
       "dotted number within 30 characters. It is an upper bound on relation statements: many hits are links or examples.", "",
       "| Source project | Names project | Hits | Source versions with a hit |", "|---|---|---|---|"]
for (a, b), n in cnt.most_common(12):
    out.append(f"| {a} | {b} | {n} | {len(versions[(a, b)])} |")
out += ["", "Examples (first hit per pair):", ""]
out += [f"- {a} -> {b}: `{example[(a, b)][:140]}`" for (a, b), _ in cnt.most_common(6)]
Path("bench/audit-relations.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print("\n".join(out[:20]))
