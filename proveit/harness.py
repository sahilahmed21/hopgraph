"""C5 eval harness: run every arm on every question with one reader, score, persist, resume.

Reads : data/questions.jsonl, retriever arms, a reader provider via the gateway
Writes: results.sqlite tables `runs` and `answers` (llm_calls is written by the gateway in the same file)
Resume: rows are keyed (run_id, qid, arm); finished rows (error IS NULL) are skipped, error rows are retried.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
import time
from pathlib import Path

from .gateway import BudgetExceeded, Gateway
from .metrics import em, evidence, f1
from .pack import Context, Retriever

SYSTEM = ("Answer the question using only the numbered passages. Reply with the short answer only "
          "(a few words, no explanation). If the passages do not contain it, give your best guess.")
SYSTEM_CLOSED = "Answer the question from your own knowledge. Reply with the short answer only (a few words)."

_DDL = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, created_at REAL NOT NULL, git_sha TEXT, data_hash TEXT NOT NULL,
  snapshot_hash TEXT, config_json TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS answers (
  run_id TEXT NOT NULL, qid TEXT NOT NULL, arm TEXT NOT NULL, pids_json TEXT, tokens INTEGER,
  retr_ms REAL, e2e_ms REAL, answer TEXT, em REAL, f1 REAL, recall REAL, all_gold INTEGER,
  cost_usd REAL, error TEXT, PRIMARY KEY (run_id, qid, arm));
"""


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10,
                              check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


class Results:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript(_DDL)

    def start_run(self, run_id: str, config: dict, data_hash: str, snapshot_hash: str | None) -> None:
        row = self.db.execute("SELECT data_hash FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row and row[0] != data_hash:
            raise ValueError(f"run {run_id!r} was made on different data; refusing to resume")
        if not row:
            self.db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                            (run_id, time.time(), git_sha(), data_hash, snapshot_hash,
                             json.dumps(config, sort_keys=True), "running"))
        else:
            self.db.execute("UPDATE runs SET status='running' WHERE run_id=?", (run_id,))
        self.db.commit()

    def set_status(self, run_id: str, status: str) -> None:
        self.db.execute("UPDATE runs SET status=? WHERE run_id=?", (status, run_id))
        self.db.commit()

    def done(self, run_id: str) -> set[tuple[str, str]]:
        return {(q, a) for q, a in self.db.execute(
            "SELECT qid, arm FROM answers WHERE run_id=? AND error IS NULL", (run_id,))}

    def put(self, run_id: str, qid: str, arm: str, **v) -> None:
        cols = ("pids_json", "tokens", "retr_ms", "e2e_ms", "answer", "em", "f1", "recall", "all_gold",
                "cost_usd", "error")
        self.db.execute(f"INSERT OR REPLACE INTO answers VALUES (?,?,?,{','.join('?' * len(cols))})",
                        (run_id, qid, arm, *[v.get(c) for c in cols]))
        self.db.commit()


def build_prompt(ctx: Context, question: str) -> tuple[str, str]:
    if not ctx.passages:
        return SYSTEM_CLOSED, f"Question: {question}\nAnswer:"
    body = "\n\n".join(f"[{i}] {p.text}" for i, p in enumerate(ctx.passages, 1))
    return SYSTEM, f"Passages:\n{body}\n\nQuestion: {question}\nAnswer:"


async def run_eval(questions: list[dict], arms: list[Retriever], gateway: Gateway, reader, results: Results, *,
                   run_id: str, budget_tokens: int, concurrency: int = 4) -> dict:
    done = results.done(run_id)
    sem = asyncio.Semaphore(concurrency)
    stats = {"written": 0, "errors": 0, "skipped": 0}
    stop = asyncio.Event()

    async def one(q: dict, arm: Retriever) -> None:
        if (q["id"], arm.name) in done:
            stats["skipped"] += 1
            return
        if stop.is_set():
            return
        async with sem:
            t0 = time.perf_counter()
            try:
                ctx = await arm.retrieve(q["question"], budget_tokens)
                retr_ms = ctx.latency_ms or (time.perf_counter() - t0) * 1000
                system, user = build_prompt(ctx, q["question"])
                r = await gateway.chat_full(reader, system, user, temperature=0.0)
            except BudgetExceeded:
                stop.set()
                return
            except Exception as e:  # noqa: BLE001 - recorded as an error row, never dropped
                results.put(run_id, q["id"], arm.name, error=f"{type(e).__name__}: {e}"[:500])
                stats["errors"] += 1
                return
            rec, allg = evidence(ctx.pids, q["gold_pids"])
            results.put(run_id, q["id"], arm.name, pids_json=json.dumps(ctx.pids), tokens=ctx.tokens,
                        retr_ms=retr_ms, e2e_ms=retr_ms + r["ms"], answer=r["text"].strip(),
                        em=em(r["text"], q["aliases"]), f1=f1(r["text"], q["aliases"]),
                        recall=rec, all_gold=allg, cost_usd=r["usd"] + ctx.extra_usd)
            stats["written"] += 1

    # Warm per-question inputs (query embeddings) outside the timed retrieval, so no arm's latency pays for an API
    # call that another arm's cache fill made free. Only questions that still need an answer are prepared.
    for a in arms:
        pending = [q for q in questions if (q["id"], a.name) not in done]
        if pending and hasattr(a, "prepare"):
            await a.prepare(pending)
    await asyncio.gather(*[one(q, a) for q in questions for a in arms])
    stats["status"] = "partial" if stop.is_set() else "complete"
    results.set_status(run_id, stats["status"])
    return stats
