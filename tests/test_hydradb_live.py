"""Live HydraDB checks (S0). Skipped unless PROVEIT_HYDRA_URI and PROVEIT_HYDRA_TOKEN are set.

Run:  docker compose -f deploy/docker-compose.yml up -d
      PROVEIT_HYDRA_URI=bolt://127.0.0.1:7687 PROVEIT_HYDRA_TOKEN=$(cat deploy/token.txt) pytest tests/test_hydradb_live.py
Each test uses its own namespace, so reruns do not collide.
"""
import asyncio
import os
import uuid

import pytest

from proveit.graph_retriever import GraphRetriever, PlainStore

URI, TOKEN = os.environ.get("PROVEIT_HYDRA_URI"), os.environ.get("PROVEIT_HYDRA_TOKEN")
pytestmark = pytest.mark.skipif(not (URI and TOKEN), reason="HydraDB not configured")

from tests.test_graph_retriever import CORPUS, FACTS, QUESTION, TEXT  # noqa: E402


def run(c):
    return asyncio.run(c)


def ns():
    return "t" + uuid.uuid4().hex[:10]


async def fill(sg):
    for pid, facts in FACTS.items():
        t, x = TEXT[pid]
        await sg.insert.text(f"{t}. {x}", source_id=pid, facts=facts)


def test_insert_and_graph_retrieval_on_hydradb(tmp_path):
    import selfgraph as sg_mod

    async def go():
        async with sg_mod.SelfGraph(store=sg_mod.HydraDBStore(URI, auth=TOKEN), namespace=ns(), llm=None) as sg:
            await fill(sg)
            ctx = await GraphRetriever(sg, CORPUS, seeds="bm25", r_max=10).retrieve(QUESTION, 400)
            facts = await sg.export_facts()
            return ctx, facts

    ctx, facts = run(go())
    assert ctx.pids[:3] == ["pA", "pB", "pC"] and ctx.trace["missing_pids"] == 0
    assert run(PlainStore(facts, CORPUS).retrieve(QUESTION, 400)).pids[:3] == ["pA", "pB", "pC"]


def test_sqlite_snapshot_imports_into_empty_hydradb_namespace_with_same_retrieval(tmp_path):
    import selfgraph as sg_mod

    async def go():
        async with sg_mod.SelfGraph(store=sg_mod.SQLiteStore(str(tmp_path / "s.sqlite")), llm=None) as src:
            await fill(src)
            rows = await src.export_snapshot()
            a = await GraphRetriever(src, CORPUS, seeds="bm25", r_max=10).retrieve(QUESTION, 400)
        async with sg_mod.SelfGraph(store=sg_mod.HydraDBStore(URI, auth=TOKEN), namespace=ns(), llm=None) as dst:
            counts = await dst.import_snapshot(rows)
            b = await GraphRetriever(dst, CORPUS, seeds="bm25", r_max=10).retrieve(QUESTION, 400)
        return a, b, counts

    a, b, counts = run(go())
    assert counts and a.pids == b.pids and [p.why for p in a.passages] == [p.why for p in b.passages]
