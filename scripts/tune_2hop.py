"""Choose the dsge-2hop variant on 2Wiki `w2`, retrieval only (bench/prereg-2hop.md, Part A).

Metric: all-gold at 1,000 tokens over the w2 eval questions. Rule: the higher of variants A and B wins, a tie goes to A.
Stop rule 1: the chosen variant must beat both dense-2hop and dsge-dict. The follow-up queries come from the gateway
cache of the earlier dense-2hop run, so this should spend nothing; the ledger line printed at the end says what it did.
Writes bench/frozen-2hop.json and bench/tune-2hop.md.

Run: PYTHONPATH=. python scripts/tune_2hop.py   (env PROVEIT_AZURE_*, PROVEIT_PRICES)
"""
import asyncio
import json
import os
from pathlib import Path
from statistics import mean

from proveit.dsge import DSGE, DSGE2Hop, DictIndex, evidence_rows
from proveit.gateway import Gateway, Ledger, make_provider
from proveit.ingest import load_jsonl
from proveit.metrics import evidence
from proveit.retrievers import Dense, Dense2Hop

DATA, SNAP, BUDGET = Path("data2wiki"), Path("results/w2-snapshot.jsonl"), 1000
EMBEDDER, READER = "azure:text-embedding-3-small", "azure:gpt-5.4-mini-assistant-dev"


async def main() -> None:
    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    led = Ledger("results/tune-2hop.sqlite")
    gw = Gateway(cache_dir="cache", ledger=led, run_id="tune-2hop", mode="live", cap_usd=1.0, concurrency=8)
    emb, reader = make_provider(EMBEDDER, prices), make_provider(READER, prices)
    qs = [q for q in load_jsonl(DATA / "questions.jsonl") if q["split"] == "eval"]
    dense = await Dense.build(load_jsonl(DATA / "corpus.jsonl"), gw, emb)
    await dense.prepare(qs)
    fz = json.loads(Path("bench/frozen.json").read_text(encoding="utf-8"))
    dsge = DSGE(dense, DictIndex(evidence_rows(SNAP)), seeds=fz["seeds"], lam=fz["lam"], hub_cap=fz["hub_cap"])
    two = Dense2Hop(dense, gw, reader)
    arms = {"dense-2hop": two, "dsge-dict": dsge, "A": DSGE2Hop(two, dsge, "A"), "B": DSGE2Hop(two, dsge, "B")}
    res, ok = {}, []
    for q in qs:  # a question whose follow-up the provider refuses (content filter) is an error row in `eval`: dropped here too
        try:
            await two.follow_up(q["question"], (await dense.passages(q["question"])))
            ok.append(q)
        except Exception as e:  # noqa: BLE001 - counted and printed
            print("excluded", q["id"], type(e).__name__, flush=True)
    qs = ok
    for name, arm in arms.items():
        gold = []
        for q in qs:
            gold.append(evidence((await arm.retrieve(q["question"], BUDGET)).pids, q["gold_pids"])[1])
        res[name] = mean(gold)
        print(name, round(res[name], 4), flush=True)
    best = "A" if res["A"] >= res["B"] else "B"
    passed = res[best] > max(res["dense-2hop"], res["dsge-dict"])
    out = {"selected_on": "w2", "n": len(qs), "variant": best, "all_gold": res, "stop_rule_1_passed": passed, "budget": BUDGET}
    Path("bench/frozen-2hop.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    rows = ["# dsge-2hop variant choice on w2 (retrieval only, all-gold at 1,000 tokens)", "", f"n = {len(qs)}.", "",
            "| arm | all-gold |", "|---|---|"] + [f"| {k} | {v:.3f} |" for k, v in res.items()]
    rows += ["", f"Selected: variant `{best}`. Stop rule 1 ({'passed' if passed else 'FAILED: not run on w3'})."]
    Path("bench/tune-2hop.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
    spent = led.total() if hasattr(led, "total") else "see results/tune-2hop.sqlite"
    print(json.dumps(out), "spent:", spent)


if __name__ == "__main__":
    asyncio.run(main())
