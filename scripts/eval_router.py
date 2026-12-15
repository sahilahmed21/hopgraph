"""Score the question-text router (bench/prereg-router.md) without spending: w2 retrieval only, w3 from stored answers.

Run: PYTHONPATH=. python scripts/eval_router.py   (w2 part needs env PROVEIT_AZURE_*, PROVEIT_PRICES; all calls are cached)
"""
import asyncio
import collections
import gzip
import json
import os
from pathlib import Path
from statistics import mean

from proveit.dsge import DSGE, DSGE2Hop, DSGERoute, DictIndex, evidence_rows
from proveit.gateway import Gateway, Ledger, make_provider
from proveit.ingest import load_jsonl
from proveit.metrics import evidence, paired_bootstrap
from proveit.retrievers import Dense, Dense2Hop

READER, EMBEDDER = "azure:gpt-5.4-mini-assistant-dev", "azure:text-embedding-3-small"


def w3_replay(lines: list[str]) -> None:
    b = json.load(gzip.open("bench/answers/b6-w3.json.gz", "rt", encoding="utf-8"))
    by = collections.defaultdict(dict)
    for r in b["rows"]:
        d = dict(zip(b["columns"], r))
        by[d["arm"]][d["qid"]] = d
    qs = {q["id"]: q for q in load_jsonl(Path("data2wiki-c/questions.jsonl"))}
    ok = sorted(set.intersection(*[{q for q, d in by[a].items() if d["error"] is None} for a in by]))
    rx = DSGERoute.RX
    routed = {q: by["dsge-dict" if rx.search(qs[q]["question"]) else "dsge-2hop"][q] for q in ok}
    by["dsge-route"] = routed
    lines += [f"w3 replay, {len(ok)} paired questions", "", "| arm | F1 | all-gold |", "|---|---|---|"]
    for a in ("dense-2hop", "dsge-dict", "dsge-2hop", "dsge-route"):
        lines.append(f"| {a} | {mean(by[a][q]['f1'] for q in ok):.3f} | {mean(by[a][q]['all_gold'] for q in ok):.3f} |")
    lines.append("")
    for ref in ("dense-2hop", "dsge-dict", "dsge-2hop"):
        for m in ("f1", "all_gold"):
            p = paired_bootstrap([float(routed[q][m]) for q in ok], [float(by[ref][q][m]) for q in ok])
            lines.append(f"- dsge-route minus {ref} {m}: {p['diff']:+.3f} [{p['lo']:+.3f}, {p['hi']:+.3f}]")


async def w2_retrieval(lines: list[str]) -> None:
    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    gw = Gateway(cache_dir="cache", ledger=Ledger("results/route-w2.sqlite"), run_id="route-w2", mode="live", cap_usd=1.0, concurrency=8)
    emb, reader = make_provider(EMBEDDER, prices), make_provider(READER, prices)
    qs = [q for q in load_jsonl(Path("data2wiki/questions.jsonl")) if q["split"] == "eval"]
    dense = await Dense.build(load_jsonl(Path("data2wiki/corpus.jsonl")), gw, emb)
    await dense.prepare(qs)
    fz = json.loads(Path("bench/frozen.json").read_text(encoding="utf-8"))
    plain = DSGE(dense, DictIndex(evidence_rows(Path("results/w2-snapshot.jsonl"))), seeds=fz["seeds"], lam=fz["lam"], hub_cap=fz["hub_cap"])
    two = Dense2Hop(dense, gw, reader)
    both = DSGE2Hop(two, plain, json.loads(Path("bench/frozen-2hop.json").read_text())["variant"])
    arms = {"dense-2hop": two, "dsge-dict": plain, "dsge-2hop": both, "dsge-route": DSGERoute(plain, both)}
    ok = []
    for q in qs:
        try:
            await two.follow_up(q["question"], await dense.passages(q["question"]))
            ok.append(q)
        except Exception:  # noqa: BLE001 - content-filtered follow-up: an error row in `eval`, dropped from every arm
            pass
    lines += [f"w2 retrieval only, {len(ok)} questions, all-gold at 1,000 tokens", "", "| arm | all-gold |", "|---|---|"]
    for name, arm in arms.items():
        g = mean([evidence((await arm.retrieve(q["question"], 1000)).pids, q["gold_pids"])[1] for q in ok])
        lines.append(f"| {name} | {g:.3f} |")


async def main() -> None:
    lines = ["# Router (exploratory; bench/prereg-router.md)", ""]
    await w2_retrieval(lines)
    lines.append("")
    w3_replay(lines)
    Path("bench/report-router.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


asyncio.run(main())
