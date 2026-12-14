"""Build proveit/web/review.json: for each project, the change records between adjacent versions (docs projects) or the
release notes of each version (changelog projects), straight from data_vqs. No model call, no hand-written text."""
import json
from collections import defaultdict
from pathlib import Path

from proveit import vqs
from proveit.ingest import load_jsonl

corpus = load_jsonl(Path("data_vqs/corpus.jsonl"))
changes = load_jsonl(Path("data_vqs/changes.jsonl"))
reg = vqs.registry(corpus)
recs, projects = {}, {}
for p, vers in reg.items():
    projects[p] = {"versions": vers, "kind": "docs", "pairs": defaultdict(list), "notes": defaultdict(list)}
for c in changes:
    P = projects[c["project"]]
    if c["also"] not in P["versions"] or c["version"] not in P["versions"]:
        raise SystemExit(f"change record outside the registry: {c['pid']}")
    P["pairs"][f"{c['also']}>{c['version']}"].append(c["pid"])
    recs[c["pid"]] = {"t": c["text"].split(": ", 1)[-1][:300], "f": c["family"].split("/", 1)[-1]}
has_changes = {c["project"] for c in changes}
for r in corpus:
    if r["project"] in has_changes:
        continue
    P = projects[r["project"]]
    P["kind"] = "changelog"
    if len(P["notes"][r["version"]]) < 3:
        P["notes"][r["version"]].append(r["pid"])
        recs[r["pid"]] = {"t": r["text"][:300], "f": r["family"].split("/", 1)[-1]}
for P in projects.values():
    P["pairs"], P["notes"] = dict(P["pairs"]), dict(P["notes"])
    if P["kind"] == "docs":
        del P["notes"]
    else:
        del P["pairs"]
out = {"source": "data_vqs (VersionQA-Software revision 6b76a11a)", "projects": projects, "records": recs}
Path("proveit/web/review.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print({p: (v["kind"], len(v["versions"])) for p, v in projects.items()}, len(recs), Path("proveit/web/review.json").stat().st_size // 1024, "KB")
