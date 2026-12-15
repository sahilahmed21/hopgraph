"""Tune the question-to-graph link on the 2Wiki `w2` sample, retrieval only (bench/prereg-link.md, Part A).

Declared grid: unit in {entity, fact} x k in {3, 5, 10, 20}; k = 0 is plain DSGE. Metric: all-gold at 1,000 tokens.
Rule: max all-gold, ties to smaller k, then `entity` before `fact`. No reader call is made; the only spend is the
one-time embedding of the graph items. Writes bench/tune-link.md and bench/frozen-link.json.

Run: PYTHONPATH=. python scripts/tune_link.py   (env PROVEIT_AZURE_*, PROVEIT_PRICES)
"""
import asyncio
import json
import os
from pathlib import Path
from statistics import mean

from proveit.dsge import DSGE, DictIndex, FactLink, evidence_rows, link_items
from proveit.gateway import Gateway, Ledger, make_provider
from proveit.ingest import load_jsonl
from proveit.metrics import evidence
from proveit.retrievers import Dense

DATA, SNAP, BUDGET = Path("data2wiki"), Path("results/w2-snapshot.jsonl"), 1000
UNITS, KS = ("entity", "fact"), (3, 5, 10, 20)
EMBEDDER = "azure:text-embedding-3-small"


async def main() -> None:
    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    gw = Gateway(cache_dir="cache", ledger=Ledger("results/tune-link.sqlite"), run_id="tune-link", mode="live",
                 cap_usd=0.5, concurrency=8)
    emb = make_provider(EMBEDDER, prices)
    qs = [q for q in load_jsonl(DATA / "questions.jsonl") if q["split"] == "eval"]
    dense = await Dense.build(load_jsonl(DATA / "corpus.jsonl"), gw, emb)
    await dense.prepare(qs)
    index = DictIndex(evidence_rows(SNAP))
    fz = json.loads(Path("bench/frozen.json").read_text(encoding="utf-8"))
    kw = dict(seeds=fz["seeds"], lam=fz["lam"], hub_cap=fz["hub_cap"])

    async def all_gold(link) -> float:
        arm = DSGE(dense, index, link=link, **kw)
        return mean([evidence((await arm.retrieve(q["question"], BUDGET)).pids, q["gold_pids"])[1] for q in qs])

    base = await all_gold(None)
    res: dict[tuple[str, int], float] = {}
    for unit in UNITS:
        link = await FactLink.build(link_items(SNAP, unit), gw, emb, 0, cache=Path(f"results/link-w2-{unit}.npz"))
        for k in KS:
            link.k = k
            res[(unit, k)] = await all_gold(link)
            print(unit, k, round(res[(unit, k)], 4), flush=True)
    best = min(res, key=lambda t: (-res[t], t[1], UNITS.index(t[0])))
    out = {"selected_on": "w2", "n": len(qs), "unit": best[0], "k": best[1], "all_gold": res[best],
           "dsge_all_gold": base, "link_helps": res[best] > base, "budget": BUDGET, **kw}
    Path("bench/frozen-link.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    rows = ["# Link tuning on w2 (retrieval only, all-gold at 1,000 tokens)", "",
            f"n = {len(qs)}. Plain DSGE (k = 0): {base:.3f}.", "", "| unit | k | all-gold |", "|---|---|---|"]
    rows += [f"| {u} | {k} | {v:.3f} |" for (u, k), v in res.items()]
    rows += ["", f"Selected: unit `{best[0]}`, k {best[1]}, all-gold {res[best]:.3f}. "
             f"Stop rule 1 ({'passed' if res[best] > base else 'FAILED: not run on w3'})."]
    Path("bench/tune-link.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(json.dumps(out))


if __name__ == "__main__":
    asyncio.run(main())
