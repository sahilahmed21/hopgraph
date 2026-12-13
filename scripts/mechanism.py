"""Why the graph arm wins (or not): compare the passages DSGE and dense packed for the same questions.

Usage (from the repo root, package installed or PYTHONPATH=.): python scripts/mechanism.py <results.sqlite> <run_id> <data dir> <embedder spec> [<out.md>]
Reads the `answers` rows of one eval run (arms dense and dsge) and the benchmark questions; ranks with the dense
retriever from the cache (replay mode, no provider calls; needs PROVEIT_AZURE_* set to any value). Writes Markdown:
- gold paragraphs DSGE packed that dense did not (added) and the reverse (lost);
- all-gold flips and how many exact-match wins had an added gold paragraph;
- per question type (2Wiki) or hop count: all-gold, EM, F1 for both arms;
- the dense rank of every added gold paragraph: how deep a vector index would have to read to find it.
"""
from __future__ import annotations

import asyncio
import collections
import json
import sqlite3
import statistics
import sys
import tempfile
from pathlib import Path

from proveit.gateway import Gateway, Ledger, make_provider
from proveit.ingest import load_jsonl
from proveit.retrievers import Dense


async def main(db: str, run: str, data: str, emb: str) -> str:
    qs = {q["id"]: q for q in load_jsonl(Path(data) / "questions.jsonl")}
    corpus = load_jsonl(Path(data) / "corpus.jsonl")
    by: dict[str, dict] = collections.defaultdict(dict)
    for qid, arm, pj, em, f1, ag, err in sqlite3.connect(db).execute(
            "select qid, arm, pids_json, em, f1, all_gold, error from answers where run_id=? and arm in ('dense','dsge')", (run,)):
        if not err:
            by[qid][arm] = {"p": set(json.loads(pj or "[]")), "em": em, "f1": f1, "ag": ag}
    paired = {q: v for q, v in by.items() if "dense" in v and "dsge" in v}
    if not paired:
        raise SystemExit(f"no paired dense/dsge rows for run {run}")
    gw = Gateway(cache_dir="cache", ledger=Ledger(str(Path(tempfile.mkdtemp()) / "l.sqlite")), run_id="mechanism", mode="replay")
    dn = await Dense.build(corpus, gw, make_provider(emb, {}))
    s = collections.Counter()
    group: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    ranks: list[int] = []
    for q, v in sorted(paired.items()):
        gold, d, g = set(qs[q]["gold_pids"]), v["dense"], v["dsge"]
        added, lost = gold & (g["p"] - d["p"]), gold & (d["p"] - g["p"])
        s["added"] += len(added); s["lost"] += len(lost); s["q_added"] += bool(added); s["q_lost"] += bool(lost)
        s["ag_up"] += g["ag"] == 1 and d["ag"] == 0; s["ag_down"] += g["ag"] == 0 and d["ag"] == 1
        if g["em"] == 1 and d["em"] == 0:
            s["wins"] += 1; s["wins_added"] += bool(added)
        if g["em"] == 0 and d["em"] == 1:
            s["losses"] += 1; s["losses_lost"] += bool(lost)
        k = qs[q].get("type") or f"{qs[q]['hops']} hops"
        c = group[k]; c["n"] += 1
        for arm, x in (("d", d), ("g", g)):
            c[arm + "ag"] += x["ag"]; c[arm + "em"] += x["em"]; c[arm + "f1"] += x["f1"]
        if added:
            rk = {corpus[i]["pid"]: r + 1 for r, (i, _) in enumerate(await dn.ranked(qs[q]["question"]))}
            ranks += [rk[p] for p in added if p in rk]
    ranks.sort()
    n = len(paired)
    out = [f"# Mechanism: run `{run}` ({n} paired questions)", "",
           f"- Gold paragraphs DSGE packed that dense did not: **{s['added']}** in {s['q_added']} questions. Lost: {s['lost']} in {s['q_lost']}.",
           f"- All-gold (every needed paragraph in context) flipped up in **{s['ag_up']}** questions and down in {s['ag_down']}.",
           f"- Exact-match wins for DSGE: {s['wins']}, of which {s['wins_added']} had an added gold paragraph. Losses: {s['losses']}, of which {s['losses_lost']} had a lost gold paragraph.", ""]
    if ranks:
        out += [f"Dense rank of the {len(ranks)} added gold paragraphs (1 = most similar to the question; a 1,000-token budget holds about 10 paragraphs): "
                f"median {statistics.median(ranks):g}, 25th percentile {ranks[len(ranks) // 4]}, 75th percentile {ranks[3 * len(ranks) // 4]}, max {ranks[-1]}.", "",
                "| within dense top-k | " + " | ".join(str(k) for k in (10, 20, 50, 100)) + " |", "|---|---|---|---|---|",
                "| added gold paragraphs | " + " | ".join(str(sum(r <= k for r in ranks)) for k in (10, 20, 50, 100)) + " |", ""]
    out += ["| question group | n | all-gold dense | all-gold DSGE | EM dense | EM DSGE | F1 dense | F1 DSGE |", "|---|---|---|---|---|---|---|---|"]
    for k, c in sorted(group.items()):
        m = c["n"]
        out.append(f"| {k} | {m} | {c['dag'] / m:.3f} | {c['gag'] / m:.3f} | {c['dem'] / m:.3f} | {c['gem'] / m:.3f} | {c['df1'] / m:.3f} | {c['gf1'] / m:.3f} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    text = asyncio.run(main(*sys.argv[1:5]))
    if len(sys.argv) > 5:
        Path(sys.argv[5]).write_text(text, encoding="utf-8")
    print(text)
