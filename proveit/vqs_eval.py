"""VersionQA-Software runner (bench/prereg-vqs.md): change records, graph load, dev/test eval, judge, report.

Run  : python -m proveit.vqs_eval {changes|graph|eval|report} ...   (env PROVEIT_AZURE_*, PROVEIT_PRICES, PROVEIT_HYDRA_TOKEN)
Reads: data_vqs/{corpus,questions}.jsonl, data_vqs/changes.jsonl
Writes: data_vqs/changes.jsonl; a results SQLite file with table `vqs_answers` (llm_calls is written by the gateway)
Resume: a row is keyed (run_id, qid, arm); finished rows (error IS NULL) are skipped. Judge calls use run id `<run>-judge`.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import sqlite3
import statistics
import time
from collections import defaultdict
from pathlib import Path

from .gateway import BudgetExceeded, Gateway, Ledger, make_provider
from .ingest import load_jsonl
from .pack import Context
from .retrievers import Bm25, ClosedBook, Dense, Hybrid
from . import vqs

READER_SYSTEM = ("Answer the question using only the numbered passages. Be concise: one or two sentences with the "
                 "specific facts asked for. If the passages do not contain the answer, say what they do show.")
CLOSED_SYSTEM = "Answer the question from your own knowledge. Be concise: one or two sentences."
JUDGE_SYSTEM = ("You grade an answer against a reference answer for a software documentation question. Reply with "
                "exactly CORRECT or INCORRECT. CORRECT means the answer states the facts the question asks for and "
                "the reference gives (same versions, names, values, and the same yes/no polarity); extra detail is "
                "fine, wording may differ. INCORRECT means a needed fact is missing, wrong, or contradicts the "
                "reference. Judge only what the question asks.")
CHANGE_TYPES = ("Change Retrieval (e)", "Change Retrieval (i)")
ARMS = ("closed", "naive", "hybrid", "vfilter", "vfilter-diff", "graph", "graph-dict")
DDL = """CREATE TABLE IF NOT EXISTS vqs_answers (
  run_id TEXT NOT NULL, qid TEXT NOT NULL, arm TEXT NOT NULL, qtype TEXT, grp TEXT, qtext TEXT, pids_json TEXT,
  tokens INTEGER, retr_ms REAL, e2e_ms REAL, answer TEXT, correct INTEGER, judge TEXT, cost_usd REAL, judge_usd REAL,
  error TEXT, PRIMARY KEY (run_id, qid, arm));"""


def prompt(ctx: Context, q: str) -> tuple[str, str]:
    if not ctx.passages:
        return CLOSED_SYSTEM, f"Question: {q}\nAnswer:"
    body = "\n\n".join(f"[{i}] {p.text}" for i, p in enumerate(ctx.passages, 1))
    return READER_SYSTEM, f"Passages:\n{body}\n\nQuestion: {q}\nAnswer:"


_YN = re.compile(r"^\W*(yes|no)\b", re.I)


def yn_check(gold: str, answer: str) -> bool | None:
    """Code check for yes/no gold: answer must open with the same word. None if gold is not yes/no."""
    g = _YN.match(gold)
    if not g:
        return None
    a = _YN.match(answer)
    return bool(a) and a.group(1).lower() == g.group(1).lower()


def judge_prompt(q: dict, answer: str) -> str:
    return f"Question: {q['question']}\nReference answer: {q['answer']}\nAnswer to grade: {answer}\nGrade:"


def parse_judge(text: str) -> int | None:
    t = text.strip().upper()
    if t.startswith("INCORRECT"):
        return 0
    if t.startswith("CORRECT"):
        return 1
    return None


def spec_prices() -> dict:
    return json.loads(os.environ.get("PROVEIT_PRICES", "{}"))


def load_data(data: Path):
    rows = load_jsonl(data / "corpus.jsonl")
    chg = load_jsonl(data / "changes.jsonl") if (data / "changes.jsonl").exists() else []
    qs = load_jsonl(data / "questions.jsonl")
    return rows, chg, qs


def make_gw(a, run_id: str, cap: float | None) -> Gateway:
    return Gateway(cache_dir=a.cache, ledger=Ledger(a.results), run_id=run_id, mode=a.mode, cap_usd=cap,
                   concurrency=a.concurrency)


# ---- commands -------------------------------------------------------------------------------------------------

async def cmd_changes(a) -> None:
    rows, _, _ = load_data(a.data)
    gw = make_gw(a, a.run_id, a.cap_usd)
    reader = make_provider(a.reader, spec_prices())
    print(json.dumps(await vqs.write_changes(rows, gw, reader, a.data / "changes.jsonl", a.concurrency)))


async def cmd_graph(a) -> None:
    from selfgraph import HydraDBStore, SelfGraph

    from .dsge import HydraIndex
    rows, chg, _ = load_data(a.data)
    pool = rows + chg
    reg = vqs.registry(rows)
    async with SelfGraph(store=HydraDBStore(a.hydra_uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"]),
                         namespace=a.namespace) as g:
        res = await vqs.load_graph(g, pool)
        ver = await vqs.verify_graph(HydraIndex(g.run_cypher, a.namespace), pool)
    out = {"sources": res["sources"], "failed": len(res["failed"]), "first_failed": res["failed"][:3], **ver}
    print(json.dumps(out)[:2000])
    if res["failed"] or ver["mismatched"]:
        raise SystemExit("graph load incomplete: not usable for the graph arms")


async def warm_embeddings(gw, emb, rows: list[dict], width: int = 8) -> None:
    """Fill the embedding cache with `width` API calls in flight (Dense.build alone sends them one at a time)."""
    from .retrievers import passage_text
    texts = [passage_text(r) for r in rows]
    sem = asyncio.Semaphore(width)

    async def one(i: int) -> None:
        async with sem:
            await gw.embed(emb, texts[i:i + emb.embed_batch])

    await asyncio.gather(*[one(i) for i in range(0, len(texts), emb.embed_batch)])


async def build_arms(a, gw, names: list[str], chunk_rows: list[dict], pool: list[dict]):
    prices = spec_prices()
    emb = make_provider(a.embedder, prices)
    reg = vqs.registry(chunk_rows)
    arms: dict = {}
    if "closed" in names:
        arms["closed"] = ClosedBook()
    if gw.mode == "live":
        await warm_embeddings(gw, emb, pool)
    # one pass over the cache: the pool is the chunks followed by the change records, so the chunk index is its prefix
    full = await Dense.build(pool, gw, emb)
    bm, dn = Bm25(chunk_rows), Dense(chunk_rows, full.m[: len(chunk_rows)], gw, emb)
    if "naive" in names:
        dn.name = "naive"
        arms["naive"] = dn
    if "hybrid" in names:
        h = Hybrid(bm, dn)
        h.name = "hybrid"
        arms["hybrid"] = h
    if "vfilter" in names:
        arms["vfilter"] = vqs.Scoped("vfilter", bm, dn, chunk_rows, reg, vqs.meta_scope(chunk_rows))
    if {"vfilter-diff", "graph", "graph-dict"} & set(names):
        bm2, dn2 = Bm25(pool), full
        if "vfilter-diff" in names:
            arms["vfilter-diff"] = vqs.Scoped("vfilter-diff", bm2, dn2, pool, reg, vqs.meta_scope(pool))
        if "graph-dict" in names:
            from .dsge import DictIndex
            arms["graph-dict"] = vqs.Scoped("graph-dict", bm2, dn2, pool, reg,
                                            vqs.graph_scope(DictIndex(vqs.evidence_pairs(pool)), reg, vqs.graph_sources(pool)[1]))
        if "graph" in names:
            from selfgraph import HydraDBStore, SelfGraph

            from .dsge import HydraIndex
            sg = SelfGraph(store=HydraDBStore(a.hydra_uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"]), namespace=a.namespace)
            await sg.__aenter__()
            ix = HydraIndex(sg.run_cypher, a.namespace)
            bad = (await vqs.verify_graph(ix, pool))["mismatched"]
            if bad:
                raise SystemExit(f"HydraDB store does not match the corpus ({len(bad)} projects): refusing to run")
            arms["graph"] = vqs.Scoped("graph", bm2, dn2, pool, reg, vqs.graph_scope(ix, reg, vqs.graph_sources(pool)[1]))
            arms["_sg"] = sg
    return arms


async def cmd_eval(a) -> None:
    rows, chg, qs = load_data(a.data)
    qs = [q for q in qs if q["split"] == a.split]
    if a.n:
        qs = qs[: a.n]
    names = a.arms.split(",")
    gw, jgw = make_gw(a, a.run_id, a.cap_usd), make_gw(a, a.run_id + "-judge", a.judge_cap_usd)
    reader = make_provider(a.reader, spec_prices())
    db = sqlite3.connect(str(a.results))
    db.executescript(DDL)
    arms = await build_arms(a, gw, names, rows, rows + chg)
    sg = arms.pop("_sg", None)
    done = {(q, ar) for q, ar in db.execute("SELECT qid, arm FROM vqs_answers WHERE run_id=? AND error IS NULL", (a.run_id,))}
    for ar in arms.values():
        if hasattr(ar, "prepare"):
            await ar.prepare(qs)
    sem, stop = asyncio.Semaphore(a.concurrency), asyncio.Event()

    async def one(q: dict, name: str) -> None:
        if (q["id"], name) in done or stop.is_set():
            return
        async with sem:
            base = (a.run_id, q["id"], name, q["type"], q["group"], q["question"])
            try:
                t0 = time.perf_counter()
                ctx = await arms[name].retrieve(q["question"], a.budget)
                retr = ctx.latency_ms or (time.perf_counter() - t0) * 1000
                system, user = prompt(ctx, q["question"])
                r = await gw.chat_full(reader, system, user, temperature=0.0)
                ans = r["text"].strip()
                ok, jtxt, jusd = yn_check(q["answer"], ans), "code", 0.0
                if ok is None:
                    jr = await jgw.chat_full(reader, JUDGE_SYSTEM, judge_prompt(q, ans), temperature=0.0)
                    ok, jtxt, jusd = parse_judge(jr["text"]), jr["text"].strip()[:40], jr["usd"]
                    if ok is None:
                        raise ValueError(f"judge reply not CORRECT/INCORRECT: {jtxt!r}")
                db.execute("INSERT OR REPLACE INTO vqs_answers VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (*base, json.dumps(ctx.pids), ctx.tokens, retr, retr + r["ms"], ans, int(bool(ok)), jtxt,
                            r["usd"], jusd, None))
            except BudgetExceeded:
                stop.set()
                return
            except Exception as e:  # noqa: BLE001 - recorded as an error row, never dropped
                db.execute("INSERT OR REPLACE INTO vqs_answers (run_id,qid,arm,qtype,grp,qtext,error) VALUES (?,?,?,?,?,?,?)",
                           (*base, f"{type(e).__name__}: {e}"[:500]))
            db.commit()

    await asyncio.gather(*[one(q, n) for q in qs for n in names])
    if sg is not None:
        await sg.__aexit__(None, None, None)
    print(json.dumps({"run": a.run_id, "status": "partial" if stop.is_set() else "complete"}))


# ---- report ---------------------------------------------------------------------------------------------------

def cluster_bootstrap(diffs: dict[str, list[float]], n: int = 10_000, seed: int = 0) -> tuple[float, float, float]:
    """Mean paired difference with a 95% interval, resampling whole groups (a repeated question stays together)."""
    keys = sorted(diffs)
    rnd = random.Random(seed)
    tot = {k: (sum(v), len(v)) for k, v in diffs.items()}
    pt = sum(s for s, _ in tot.values()) / sum(c for _, c in tot.values())
    means = []
    for _ in range(n):
        s = c = 0
        for _ in keys:
            a, b = tot[keys[rnd.randrange(len(keys))]]
            s, c = s + a, c + b
        means.append(s / c)
    means.sort()
    return pt, means[int(0.025 * n)], means[int(0.975 * n) - 1]


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else float("nan")


def build_report(db: sqlite3.Connection, run_id: str, reference: str, chunk_pids: dict[str, set[str]] | None = None) -> str:
    cur = db.execute("SELECT qid,arm,qtype,grp,qtext,pids_json,tokens,retr_ms,e2e_ms,correct,cost_usd,judge_usd,error "
                     "FROM vqs_answers WHERE run_id=?", (run_id,))
    R = [dict(zip(("qid", "arm", "qtype", "grp", "qtext", "pids", "tokens", "retr", "e2e", "ok", "cost", "jcost", "err"), r))
         for r in cur]
    arms = sorted({r["arm"] for r in R}, key=lambda x: ARMS.index(x) if x in ARMS else 99)
    errs = {a: sum(1 for r in R if r["arm"] == a and r["err"]) for a in arms}
    good = {(r["qid"], r["arm"]): r for r in R if not r["err"]}
    qids = sorted({q for q, _ in good if all((q, a) in good for a in arms)})  # pairing: questions every arm answered
    lines = [f"# VersionQA-Software report: {run_id}", "",
             f"Questions answered by every arm: {len(qids)}. Rows with errors dropped from pairing: "
             + ", ".join(f"{a} {errs[a]}" for a in arms), "",
             "| arm | accuracy | per distinct text | tokens (mean) | cost/q | retr ms p50 / p95 | e2e ms p50 / p95 |",
             "|---|---|---|---|---|---|---|"]
    for a in arms:
        rs = [good[(q, a)] for q in qids]
        by_text: dict[str, list[int]] = defaultdict(list)
        for r in rs:
            by_text[r["qtext"]].append(r["ok"])
        lines.append(f"| {a} | {statistics.mean(r['ok'] for r in rs):.3f} | "
                     f"{statistics.mean(statistics.mean(v) for v in by_text.values()):.3f} | "
                     f"{statistics.mean(r['tokens'] for r in rs):.0f} | ${statistics.mean(r['cost'] + r['jcost'] for r in rs):.5f} | "
                     f"{pct([r['retr'] for r in rs], .5):.0f} / {pct([r['retr'] for r in rs], .95):.0f} | "
                     f"{pct([r['e2e'] for r in rs], .5):.0f} / {pct([r['e2e'] for r in rs], .95):.0f} |")
    types = sorted({good[(q, arms[0])]["qtype"] for q in qids})
    lines += ["", "## Accuracy by question type", "", "| type | n | " + " | ".join(arms) + " |", "|---|---|" + "---|" * len(arms)]
    for t in types:
        qs = [q for q in qids if good[(q, arms[0])]["qtype"] == t]
        lines.append(f"| {t} | {len(qs)} | " + " | ".join(f"{statistics.mean(good[(q, a)]['ok'] for q in qs):.3f}" for a in arms) + " |")

    def paired(a: str, b: str, only: tuple[str, ...] | None = None) -> str:
        d: dict[str, list[float]] = defaultdict(list)
        for q in qids:
            if only and good[(q, a)]["qtype"] not in only:
                continue
            d[good[(q, a)]["grp"]].append(good[(q, a)]["ok"] - good[(q, b)]["ok"])
        if not d:
            return "n/a"
        m, lo, hi = cluster_bootstrap(d)
        return f"{m:+.3f} [{lo:+.3f}, {hi:+.3f}] over {sum(len(v) for v in d.values())} rows / {len(d)} groups"

    lines += ["", f"## Paired differences (95% interval, group-cluster bootstrap, 10,000 resamples)", ""]
    for a in arms:
        if a != reference and reference in arms:
            lines.append(f"- {a} minus {reference}: {paired(a, reference)}")
    if "vfilter-diff" in arms and "vfilter" in arms:
        lines.append(f"- H2' vfilter-diff minus vfilter on change types: {paired('vfilter-diff', 'vfilter', CHANGE_TYPES)}")
    for x, y in (("graph", "graph-dict"), ("graph", "vfilter-diff")):
        if x in arms and y in arms:
            same = [q for q in qids if good[(q, x)]["pids"] == good[(q, y)]["pids"]]
            lines.append(f"- H3' {x} retrieves the same passages as {y} on {len(same)}/{len(qids)} questions "
                         f"({100 * len(same) / max(1, len(qids)):.1f}%)")
    lines += ["", f"Total spend in this run (reader + judge, assumed prices): ${sum((r['cost'] or 0) + (r['jcost'] or 0) for r in R):.4f}"]
    return "\n".join(lines) + "\n"


def cmd_report(a) -> None:
    db = sqlite3.connect(str(a.results))
    txt = build_report(db, a.run_id, a.reference)
    Path(a.out).write_text(txt, encoding="utf-8")
    print(txt)


def main() -> None:
    p = argparse.ArgumentParser(prog="proveit.vqs_eval")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("changes", "graph", "eval", "report"):
        s = sub.add_parser(name)
        s.add_argument("--data", type=Path, default=Path("data_vqs"))
        s.add_argument("--cache", default="cache")
        s.add_argument("--results", default="results/vqs-results.sqlite")
        s.add_argument("--run-id", default="vqs")
        s.add_argument("--mode", default="live", choices=("live", "replay", "fresh"))
        s.add_argument("--concurrency", type=int, default=4)
        s.add_argument("--reader", default="azure:gpt-5.4-mini-assistant-dev")
        s.add_argument("--embedder", default="azure:text-embedding-3-small")
        s.add_argument("--cap-usd", type=float, default=None)
        s.add_argument("--hydra-uri", default="bolt://127.0.0.1:7693")
        s.add_argument("--namespace", default="vqs")
        if name == "eval":
            s.add_argument("--split", required=True, choices=("dev", "test"))
            s.add_argument("--arms", default=",".join(ARMS))
            s.add_argument("--budget", type=int, default=1500)
            s.add_argument("--n", type=int, default=0)
            s.add_argument("--judge-cap-usd", type=float, default=None)
        if name == "report":
            s.add_argument("--reference", default="naive")
            s.add_argument("--out", default="results/report-vqs.md")
    a = p.parse_args()
    if a.cmd == "report":
        cmd_report(a)
    else:
        asyncio.run({"changes": cmd_changes, "graph": cmd_graph, "eval": cmd_eval}[a.cmd](a))


if __name__ == "__main__":
    main()
