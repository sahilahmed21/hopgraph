"""EntitySeeder: our own embedding seeds (numpy matrix) feeding SelfGraph retrieve(entity_ids=...).
Replaces SelfGraph's seeds="embeddings", which keeps every entity vector as Python floats in RAM and scores them
in pure Python per query (35.7k entities x 1536 dims did not fit in memory here)."""
import asyncio
import hashlib
import re

import numpy as np
import pytest

from proveit.gateway import Gateway, Ledger
from proveit.graph_retriever import EntitySeeder, GraphRetriever
from tests.test_graph_retriever import CORPUS, FACTS, QUESTION, TEXT

DIM = 64


def hv(t):
    v = [0.0] * DIM
    for w in re.findall(r"\w+", t.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    return v


class Emb:
    name, model, embed_batch, price = "fake", "hash", 100, None

    def __init__(self):
        self.batches = []

    def chat(self, *a):
        raise AssertionError

    def embed(self, texts):
        self.batches.append(len(texts))
        return {"vectors": [hv(t) for t in texts], "in_tok": 1}


def run(c):
    return asyncio.run(c)


ENTS = [{"id": "album:green", "type": "album", "name": "Green"},
        {"id": "person:steve-hillage", "type": "person", "name": "Steve Hillage"},
        {"id": "city:london", "type": "city", "name": "London"},
        {"id": "river:thames", "type": "river", "name": "Thames"}]


def gw(tmp_path):
    return Gateway(cache_dir=tmp_path / "c", ledger=Ledger(":memory:"), run_id="s")


def test_top_k_ranks_by_cosine_and_caps_k(tmp_path):
    s = run(EntitySeeder.build(ENTS, gw(tmp_path), Emb(), tmp_path / "v.npz"))
    top = run(s.top("album Green", k=2))
    assert top[0][0] == "album:green" and len(top) <= 2 and top[0][1] > 0
    assert [t[1] for t in top] == sorted((t[1] for t in top), reverse=True)


def test_vectors_saved_and_reused_without_calling_the_embedder(tmp_path):
    e1 = Emb()
    run(EntitySeeder.build(ENTS, gw(tmp_path), e1, tmp_path / "v.npz"))
    e2 = Emb()
    s = run(EntitySeeder.build(ENTS, gw(tmp_path), e2, tmp_path / "v.npz"))
    assert e2.batches == []  # loaded from the file
    assert run(s.top("London city", k=1))[0][0] == "city:london" and e2.batches == [1]  # only the query is embedded


def test_changed_entities_invalidate_the_saved_file(tmp_path):
    run(EntitySeeder.build(ENTS, gw(tmp_path), Emb(), tmp_path / "v.npz"))
    e = Emb()
    run(EntitySeeder.build(ENTS[:3], gw(tmp_path), e, tmp_path / "v.npz"))
    assert sum(e.batches) == 3


def test_embedding_is_done_in_bounded_chunks_and_stored_as_float16(tmp_path):
    ents = [{"id": f"x:{i}", "type": "x", "name": f"name{i}"} for i in range(25)]
    e = Emb()
    s = run(EntitySeeder.build(ents, gw(tmp_path), e, tmp_path / "v.npz", chunk=10))
    assert e.batches == [10, 10, 5] and s.matrix.dtype == np.float16 and s.matrix.shape == (25, DIM)


def test_graph_retriever_with_seeder_keeps_hop_order_and_reports_scores(tmp_path):
    sg = pytest.importorskip("selfgraph")

    async def go():
        seeder = await EntitySeeder.build(ENTS, gw(tmp_path), Emb(), tmp_path / "v.npz")
        async with sg.SelfGraph(store=sg.SQLiteStore(str(tmp_path / "g.sqlite")), llm=None) as g:
            for pid, facts in FACTS.items():
                t, x = TEXT[pid]
                await g.insert.text(f"{t}. {x}", source_id=pid, facts=facts)
            return await GraphRetriever(g, CORPUS, seeder=seeder, k=3, r_max=10).retrieve(QUESTION, 400)

    ctx = run(go())
    assert ctx.pids[:3] == ["pA", "pB", "pC"] and ctx.trace["seeds"][0] == "album:green"
    assert ctx.trace["no_seeds"] is False
