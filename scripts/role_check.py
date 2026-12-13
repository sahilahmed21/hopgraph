"""Is the role SCREEN shows (proveit/screen.py ROLES) the right one? For every 2Wiki gold triple [person, rel, other]
(`other` is the person's father / mother / spouse / child / sibling) whose two entities are in the graph and linked by an
edge whose type is in ROLES, check that the role the table assigns to `other` is `rel`. Direction as extracted is the
risk: an extractor can write CHILD_OF the wrong way round. Same name matching as coverage.py; snapshot only, no database.

Usage (repo root): python scripts/role_check.py <snapshot.jsonl> <questions.jsonl> <dev.parquet>
"""
import collections
import json
import sys

from proveit.screen import ROLES, norm, role

EXPECT = {"father": "parent", "mother": "parent", "spouse": "spouse", "child": "child", "sibling": "sibling"}


def main(snapshot, questions, parquet):
    import pyarrow.parquet as pq  # pip install -e .[data]

    ids = {q["id"] for q in map(json.loads, open(questions, encoding="utf-8")) if q.get("split", "eval") == "eval"}
    gold = [t for r in pq.read_table(parquet, columns=["_id", "evidences"]).to_pylist() if r["_id"] in ids
            for t in json.loads(r["evidences"]) if t[1] in EXPECT]
    names, edges = collections.defaultdict(set), collections.defaultdict(list)  # edges[(from, to)] -> [etype]
    for line in open(snapshot, encoding="utf-8"):
        r = json.loads(line)
        if r.get("kind") == "node" and r.get("label") == "Entity":
            for n in [r["props"].get("name", "")] + list(r["props"].get("aliases") or []):
                names[norm(n)].add(r["props"]["id"])
        elif r.get("kind") == "edge" and r["type"] in ROLES and r.get("props", {}).get("is_current", True):
            edges[r["from_id"], r["to_id"]].append(r["type"])
    c = collections.Counter()
    for s, rel, o in gold:
        c[rel, "gold"] += 1
        got = [role(t, a, a) for a in names.get(norm(s), ()) for b in names.get(norm(o), ()) for t in edges.get((a, b), ())]
        got += [role(t, b, a) for a in names.get(norm(s), ()) for b in names.get(norm(o), ()) for t in edges.get((b, a), ())]
        if got:
            c[rel, "linked"] += 1
            c[rel, "right"] += EXPECT[rel] in got
    out = ["# Does the role table give the right role?", "",
           "Gold: 2Wiki `evidences` for the 500 eval questions. For each gold [person, relation, other], the graph edge between "
           "the two entities (either direction) gives `other` a role through `ROLES`; right means it equals the gold relation.", "",
           "| gold relation | gold triples | linked by a family-typed edge | role is right | role is wrong |", "|---|---|---|---|---|"]
    for rel in EXPECT:
        g, m, ok = c[rel, "gold"], c[rel, "linked"], c[rel, "right"]
        if g:
            out.append(f"| {rel} | {g} | {m} ({m / g:.0%}) | {ok} ({ok / max(m, 1):.0%} of linked) | {m - ok} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(main(*sys.argv[1:4]), end="")
