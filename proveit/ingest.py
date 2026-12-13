"""C2 ingest: insert corpus paragraphs into SelfGraph, resumable, then export a snapshot.

Reads : data/questions.jsonl, data/corpus.jsonl
Writes: SelfGraph store (SQLite for extraction, HydraDB for final runs), ingest_log table, snapshot JSONL
Unit  : insert.text(f"{title}. {text}", source_id=pid); only the entities and relations passes run.

Idempotency (verified, S2 probe on SQLiteStore with fixed facts): inserting the same source_id and text
again leaves the snapshot row counts unchanged. The ingest_log still skips finished pids so a resume
costs no LLM calls.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

LLM_TASKS = {"preferences": {"enabled": False}, "decisions": {"enabled": False}}

_DDL = """
CREATE TABLE IF NOT EXISTS ingest_log (
  pid TEXT PRIMARY KEY, status TEXT NOT NULL CHECK (status IN ('ok','failed')),
  n_entities INTEGER NOT NULL DEFAULT 0, n_relations INTEGER NOT NULL DEFAULT 0,
  error TEXT, ts REAL NOT NULL);
"""


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]


def pids_for_split(questions: list[dict], split: str | None, first: int | None = None) -> list[str]:
    """Candidate pids of the split's questions; `first` keeps only the first N questions by id (pilot runs)."""
    chosen = sorted((q for q in questions if split is None or q["split"] == split), key=lambda q: q.get("id", ""))
    seen: dict[str, None] = {}
    for q in chosen[:first]:
        for p in q["pids"]:
            seen.setdefault(p)
    return sorted(seen)


class IngestLog:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript(_DDL)

    def done(self) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT pid FROM ingest_log WHERE status='ok'")}

    def record(self, pid: str, status: str, n_ent: int = 0, n_rel: int = 0, error: str | None = None) -> None:
        self.db.execute("INSERT OR REPLACE INTO ingest_log VALUES (?,?,?,?,?,?)",
                        (pid, status, n_ent, n_rel, error, time.time()))
        self.db.commit()

    def report(self) -> dict:
        ok, ent, rel, zero_rel = self.db.execute(
            "SELECT COUNT(*),COALESCE(SUM(n_entities),0),COALESCE(SUM(n_relations),0),"
            "COALESCE(SUM(n_relations=0),0) FROM ingest_log WHERE status='ok'").fetchone()
        failed = [r[0] for r in self.db.execute("SELECT pid FROM ingest_log WHERE status='failed' ORDER BY pid")]
        return {"ok": ok, "failed": failed, "entities": ent, "relations": rel,
                "paragraphs_without_relations": zero_rel,
                "entities_per_paragraph": round(ent / ok, 2) if ok else 0.0,
                "relations_per_paragraph": round(rel / ok, 2) if ok else 0.0}


async def ingest(graph: Any, corpus: dict[str, dict], pids: list[str], log: IngestLog, *,
                 concurrency: int = 4) -> dict:
    """Insert every pid not already logged ok. A failure is logged and does not stop the others;
    errors are never swallowed: they are in the report and a rerun retries only them."""
    missing = [p for p in pids if p not in corpus]
    if missing:
        raise ValueError(f"{len(missing)} pids not in corpus, e.g. {missing[0]}")
    finished = log.done()
    todo = [p for p in pids if p not in finished]
    sem = asyncio.Semaphore(concurrency)

    async def one(pid: str) -> None:
        c = corpus[pid]
        async with sem:
            try:
                r = await graph.insert.text(f"{c['title']}. {c['text']}", source_id=pid)
            except Exception as e:  # noqa: BLE001 - logged below, surfaced in the report
                log.record(pid, "failed", error=f"{type(e).__name__}: {e}"[:500])
                return
        log.record(pid, "ok", len(r.entities), len(r.relations))

    await asyncio.gather(*[one(p) for p in todo])
    rep = log.report()
    rep.update(requested=len(pids), attempted=len(todo), skipped=len(pids) - len(todo))
    return rep


async def export_snapshot_file(graph: Any, path: Path) -> str:
    """Write the snapshot as JSONL; return its sha256. Row order is SelfGraph's, so the hash is only
    comparable between snapshots of the same store state."""
    rows = await graph.export_snapshot()
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) + "\n" for r in rows).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()
