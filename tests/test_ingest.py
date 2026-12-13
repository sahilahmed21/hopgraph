import asyncio
import json
from types import SimpleNamespace

import pytest

from proveit.gateway import Gateway, Ledger, SelfGraphLLM
from proveit.ingest import LLM_TASKS, IngestLog, export_snapshot_file, ingest, pids_for_split

CORPUS = {f"p{i}": {"pid": f"p{i}", "title": f"T{i}", "text": f"Text number {i} about Thing {i}."} for i in range(6)}


class FakeGraph:
    """Records inserts; pids in `fail` raise."""

    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)
        self.insert = SimpleNamespace(text=self._text)

    async def _text(self, text, *, source_id):
        self.calls.append((source_id, text))
        if source_id in self.fail:
            raise RuntimeError("boom")
        return SimpleNamespace(entities=[1, 2], relations=[1] if source_id != "p0" else [])


def run(c):
    return asyncio.run(c)


def test_pids_for_split_unique_sorted():
    qs = [{"split": "tune", "pids": ["b", "a"]}, {"split": "eval", "pids": ["c", "a"]}, {"split": "tune", "pids": ["a"]}]
    assert pids_for_split(qs, "tune") == ["a", "b"] and pids_for_split(qs, None) == ["a", "b", "c"]


def test_ingest_text_format_and_report():
    g, log = FakeGraph(), IngestLog(":memory:")
    rep = run(ingest(g, CORPUS, list(CORPUS), log, concurrency=2))
    assert sorted(s for s, _ in g.calls) == sorted(CORPUS)
    assert dict(g.calls)["p1"] == "T1. Text number 1 about Thing 1."
    assert rep["ok"] == 6 and rep["failed"] == [] and rep["paragraphs_without_relations"] == 1
    assert rep["entities_per_paragraph"] == 2.0 and rep["attempted"] == 6 and rep["skipped"] == 0


def test_failure_isolated_logged_and_only_failures_retried():
    log = IngestLog(":memory:")
    g = FakeGraph(fail={"p2"})
    rep = run(ingest(g, CORPUS, list(CORPUS), log))
    assert rep["failed"] == ["p2"] and rep["ok"] == 5
    assert "RuntimeError: boom" in log.db.execute("SELECT error FROM ingest_log WHERE pid='p2'").fetchone()[0]
    g2 = FakeGraph()
    rep2 = run(ingest(g2, CORPUS, list(CORPUS), log))
    assert [s for s, _ in g2.calls] == ["p2"] and rep2["failed"] == [] and rep2["skipped"] == 5


def test_unknown_pid_rejected_before_any_insert():
    g = FakeGraph()
    with pytest.raises(ValueError):
        run(ingest(g, CORPUS, ["p0", "nope"], IngestLog(":memory:")))
    assert g.calls == []


# -- real SelfGraph on SQLite, extraction through the gateway with a fake provider ---------------
class EmptyExtractor:
    name, model, embed_batch, price = "fake", "x", 8, None

    def __init__(self):
        self.calls = 0

    def chat(self, system, user, schema, temperature):
        self.calls += 1
        empty = {k: [] for k in schema["properties"]}
        return {"text": json.dumps(empty), "in_tok": 10, "out_tok": 1}

    def embed(self, texts):
        raise AssertionError("not used")


def test_real_selfgraph_wiring_resume_and_snapshot(tmp_path):
    selfgraph = pytest.importorskip("selfgraph")
    prov = EmptyExtractor()
    gw = Gateway(cache_dir=tmp_path / "c", ledger=Ledger(":memory:"), run_id="t")
    log = IngestLog(tmp_path / "log.sqlite")

    async def go():
        async with selfgraph.SelfGraph(store=selfgraph.SQLiteStore(str(tmp_path / "g.sqlite")),
                                       llm=SelfGraphLLM(gw, prov), llm_tasks=LLM_TASKS) as g:
            r1 = await ingest(g, CORPUS, list(CORPUS), log)
            n1 = prov.calls
            r2 = await ingest(g, CORPUS, list(CORPUS), log)
            h = await export_snapshot_file(g, tmp_path / "snap.jsonl")
            return r1, n1, r2, h

    r1, n1, r2, h = run(go())
    assert r1["ok"] == 6 and r1["failed"] == []
    assert n1 >= 6 and prov.calls == n1  # entities+relations passes ran; the resume made no new calls
    assert r2["attempted"] == 0 and len(h) == 64
    assert (tmp_path / "snap.jsonl").read_text().count("\n") > 0
