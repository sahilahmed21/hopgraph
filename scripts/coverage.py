"""How many of 2Wiki's gold relation triples (`evidences`, e.g. [Dionysius Vossius, father, Gerardus Vossius]) exist as
edges in our extracted graph. Graph quality, no LLM. Entity match: exact name or alias after lowercasing and stripping
punctuation (no fuzzy matching). An edge counts in either direction; "family-typed" means its free-text type matches a
fixed family regex (CHILD_OF, SON_OF, MARRIED, ...). Edge direction is not checked: extracted types are ambiguous.

Usage (repo root):
  python scripts/coverage.py <snapshot.jsonl> <questions.jsonl> <dev.parquet>
"""
import collections
import json
import re
import sys

FAMILY_REL = {"father", "mother", "spouse", "child", "sibling"}
FAMILY_TYPE = re.compile(r"SON|DAUGHTER|CHILD|PARENT|FATHER|MOTHER|MARRI|SPOUSE|WIFE|HUSBAND|BROTHER|SISTER|SIBLING|GRAND")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def main(snapshot, questions, parquet):
    import pyarrow.parquet as pq  # pip install -e .[data]

    ids = {q["id"] for q in map(json.loads, open(questions, encoding="utf-8")) if q.get("split", "eval") == "eval"}
    gold = {r["_id"]: json.loads(r["evidences"]) for r in pq.read_table(parquet, columns=["_id", "evidences"]).to_pylist()
            if r["_id"] in ids}
    names, adj = collections.defaultdict(set), collections.defaultdict(list)
    for line in open(snapshot, encoding="utf-8"):
        r = json.loads(line)
        if r.get("kind") == "node" and r.get("label") == "Entity":
            for n in [r["props"].get("name", "")] + list(r["props"].get("aliases") or []):
                names[norm(n)].add(r["props"]["id"])
        elif r.get("kind") == "edge" and r.get("props", {}).get("is_current", True):
            adj[r["from_id"]].append((r["to_id"], r["type"]))
            adj[r["to_id"]].append((r["from_id"], r["type"]))
    tot, ent, edge, fam = (collections.Counter() for _ in range(4))
    for triples in gold.values():
        for s, rel, o in triples:
            keys = ("all", "family" if rel in FAMILY_REL else "non-family", rel)
            a, b = names.get(norm(s), set()), names.get(norm(o), set())
            hits = [t for x in a for y, t in adj[x] if y in b] if a and b else []
            for k in keys:
                tot[k] += 1
                ent[k] += bool(a and b)
                edge[k] += bool(hits)
                fam[k] += any(FAMILY_TYPE.search(t) for t in hits)
    out = ["# Gold relation triples found as graph edges", "",
           f"Questions: {len(gold)}. Gold triples: {tot['all']}. Denominator in every row: that row's gold triples.", "",
           "| triples | n | both entities in graph | direct edge (any type) | family-typed edge |", "|---|---|---|---|---|"]
    top = [k for k, _ in tot.most_common() if k not in ("all", "family", "non-family")][:12]
    for k in ["all", "family", "non-family"] + top:
        out.append(f"| {k} | {tot[k]} | {ent[k] / tot[k]:.1%} | {edge[k] / tot[k]:.1%} | {fam[k] / tot[k]:.1%} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(main(*sys.argv[1:4]), end="")
