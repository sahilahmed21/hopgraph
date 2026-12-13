"""Screening quality, and the rule that picks the example people on the demo page. Needs the HydraDB graph.

For every person with at least one family edge (candidates come from the snapshot), run the same Screener the demo uses and
count direct relatives whose link is confirmed (one cited paragraph names both people). Reports:
  - the confirmed share over a seeded random sample of 300 people (the honest precision number);
  - the example people: most confirmed direct relatives, among people with at least 90% of direct links confirmed, at most
    2 parents, a name no other person shares and at least 3 direct relatives. Ties by id. Nothing here touches the benchmark.

Usage (repo root, PYTHONPATH=.): PROVEIT_HYDRA_TOKEN=... python scripts/screen_stats.py <snapshot.jsonl> <corpus.jsonl> <namespace>
"""
import asyncio
import collections
import json
import os
import random
import sys

from selfgraph import HydraDBStore, SelfGraph

from proveit.screen import ROLES, Screener, norm


async def main(snapshot, corpus_path, ns):
    corpus = {r["pid"]: r for r in map(json.loads, open(corpus_path, encoding="utf-8"))}
    people, linked = {}, set()
    for line in open(snapshot, encoding="utf-8"):
        r = json.loads(line)
        if r["kind"] == "node" and r["label"] == "Entity" and r["props"].get("type") == "Person":
            people[r["props"]["id"]] = r["props"]["name"]
        elif r["kind"] == "edge" and r["type"] in ROLES and r.get("props", {}).get("is_current", True):
            linked |= {r["from_id"], r["to_id"]}
    cand = sorted(p for p in linked if p in people)
    names = collections.Counter(norm(n) for n in people.values())
    sample = random.Random(0).sample(cand, min(300, len(cand)))
    async with SelfGraph(store=HydraDBStore(os.environ.get("HYDRA_URI", "bolt://127.0.0.1:7687"), auth=os.environ["PROVEIT_HYDRA_TOKEN"]),
                         namespace=ns) as g:
        sc = Screener(g.run_cypher, ns, people, corpus, hop2_people=0)  # direct relatives only: no second hop

        async def run(sid):
            return sid, (await sc.screen(sid))["relatives"]

        rows = []
        for i in range(0, len(sample), 20):
            rows += await asyncio.gather(*[run(s) for s in sample[i:i + 20]])
        tot = sum(len(r) for _, r in rows)
        ok = sum(x["confirmed"] for _, r in rows for x in r)
        out = ["# Screening quality", "",
               f"Seeded random sample of {len(sample)} people (of {len(cand)} with a family edge). Direct relatives found: {tot}. "
               f"Confirmed by a cited paragraph that names both people: {ok} ({ok / max(tot, 1):.1%}).", ""]
        best = []
        for i in range(0, len(cand), 40):
            for sid, rel in await asyncio.gather(*[run(s) for s in cand[i:i + 40]]):
                n, c = len(rel), sum(x["confirmed"] for x in rel)
                if n >= 3 and c >= 0.9 * n and names[norm(people[sid])] == 1 and sum(x["role"] == "parent" for x in rel) <= 2:
                    best.append((-c, sid))
        best.sort()
        out += ["Example people (rule in the script header):", ""] + [f"- {people[s]} ({-c} confirmed direct relatives)" for c, s in best[:8]]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(asyncio.run(main(*sys.argv[1:4])), end="")
