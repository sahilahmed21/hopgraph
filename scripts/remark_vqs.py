"""Judge agreement check (bench/prereg-vqs.md): re-mark 120 stratified test answers with the prompt order reversed.

Usage: python scripts/remark_vqs.py [run_id]   (needs PROVEIT_AZURE_*, PROVEIT_PRICES). Draws 20 answers per question type,
seeded, from rows the original judge marked with the LLM (not the yes/no code check); prints agreement and writes
bench/remark-vqs.md."""
import asyncio
import json
import random
import sqlite3
import sys
from pathlib import Path

from proveit.gateway import Gateway, Ledger, make_provider
from proveit.ingest import load_jsonl
from proveit.vqs_eval import JUDGE_SYSTEM, parse_judge, spec_prices

run = sys.argv[1] if len(sys.argv) > 1 else "vqs-test-1"
db = sqlite3.connect("results/vqs-results.sqlite")
qs = {q["id"]: q for q in load_jsonl(Path("data_vqs/questions.jsonl"))}
rows = db.execute("SELECT qid,arm,qtype,answer,correct FROM vqs_answers WHERE run_id=? AND error IS NULL AND judge!='code'",
                  (run,)).fetchall()
rnd = random.Random(0)
by: dict = {}
for r in sorted(rows):
    by.setdefault(r[2], []).append(r)
pick = [x for t in sorted(by) for x in rnd.sample(by[t], min(20, len(by[t])))]
gw = Gateway(cache_dir="cache", ledger=Ledger("results/vqs-results.sqlite"), run_id=run + "-remark", mode="live", cap_usd=0.4, concurrency=6)
prov = make_provider("azure:gpt-5.4-mini-assistant-dev", spec_prices())


async def one(r):
    q = qs[r[0]]
    u = f"Answer to grade: {r[3]}\nReference answer: {q['answer']}\nQuestion: {q['question']}\nGrade:"
    return parse_judge((await gw.chat_full(prov, JUDGE_SYSTEM, u, temperature=0.0))["text"])


async def main():
    new = await asyncio.gather(*[one(r) for r in pick])
    ok = [(r, n) for r, n in zip(pick, new) if n is not None]
    agree = sum(r[4] == n for r, n in ok)
    flips = {"CORRECT->INCORRECT": sum(r[4] == 1 and n == 0 for r, n in ok), "INCORRECT->CORRECT": sum(r[4] == 0 and n == 1 for r, n in ok)}
    txt = (f"# Judge agreement (re-mark with reversed prompt order)\n\nRun {run}. {len(ok)} of {len(pick)} LLM-judged answers "
           f"(20 per question type, seed 0) re-marked.\n\nAgreement: {agree}/{len(ok)} = {agree / len(ok):.3f}. Flips: {json.dumps(flips)}.\n\n"
           "Limit: both passes use the reader's own model family; this measures prompt-order stability, not bias against a second judge.\n")
    Path("bench/remark-vqs.md").write_text(txt, encoding="utf-8")
    print(txt)

asyncio.run(main())
