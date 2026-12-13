"""C4 graph packer and plain-store control: pure ordering unit tests plus a real SelfGraph (SQLite, fixed facts, no LLM)."""
import asyncio

import pytest

from proveit.graph_retriever import GraphRetriever, PlainStore, order_relations
from proveit.pack import Passage
from proveit.retrievers import Bm25


def run(c):
    return asyncio.run(c)


# -- order_relations ----------------------------------------------------------------------------
RELS = [("r1", "a", "b"), ("r2", "b", "c"), ("r3", "c", "d"), ("r4", "x", "y"), ("r5", "a", "e")]


def test_order_by_hop_and_unreachable_dropped():
    out = order_relations([("a", 1.0)], RELS, 10)
    assert out == [("r1", 0), ("r5", 0), ("r2", 1), ("r3", 2)]  # r4 unreachable; r1/r5 tie broken by rel id


def test_cap_and_seed_score_tiebreak_and_multi_seed():
    assert order_relations([("a", 1.0)], RELS, 2) == [("r1", 0), ("r5", 0)]
    out = order_relations([("x", 5.0), ("a", 1.0)], RELS, 10)
    assert out[0] == ("r4", 0)  # higher-scored seed wins the hop-0 tie
    assert order_relations([], RELS, 10) == []


# -- real SelfGraph graph -----------------------------------------------------------------------
TEXT = {
    "pA": ("Green", "Green is an album recorded by Steve Hillage in 1978."),
    "pB": ("Steve Hillage", "The guitarist was born in London and later moved to Wales."),
    "pC": ("London", "London sits on the Thames and has millions of residents."),
    "d1": ("Green album review", "This review of the Green album praises the album cover and album title."),
    "d2": ("Album sales", "Album sales for green coloured vinyl rose; the album is popular."),
    "d3": ("Cooking", "Boil water and add salt."),
}
CORPUS = {k: {"pid": k, "title": t, "text": x} for k, (t, x) in TEXT.items()}
FACTS = {
    "pA": {"entities": [{"type": "album", "name": "Green"}, {"type": "person", "name": "Steve Hillage"}],
           "relations": [{"from_entity": "album:green", "type": "ALBUM_BY", "to_entity": "person:steve-hillage"}]},
    "pB": {"entities": [{"type": "person", "name": "Steve Hillage"}, {"type": "city", "name": "London"}],
           "relations": [{"from_entity": "person:steve-hillage", "type": "BORN_IN", "to_entity": "city:london"}]},
    "pC": {"entities": [{"type": "city", "name": "London"}, {"type": "river", "name": "Thames"}],
           "relations": [{"from_entity": "city:london", "type": "ON", "to_entity": "river:thames"}]},
}
QUESTION = "Which album titled Green is popular?"


async def build_graph(tmp_path):
    sg = pytest.importorskip("selfgraph")
    g = sg.SelfGraph(store=sg.SQLiteStore(str(tmp_path / "g.sqlite")), llm=None)
    await g.__aenter__()
    for pid, facts in FACTS.items():
        t, x = TEXT[pid]
        await g.insert.text(f"{t}. {x}", source_id=pid, facts=facts)
    return g


def test_graph_reaches_second_hop_paragraph_that_shares_no_words_with_question(tmp_path):
    async def go():
        g = await build_graph(tmp_path)
        try:
            gr = GraphRetriever(g, CORPUS, seeds="bm25", depth=3, r_max=10)
            ctx = await gr.retrieve(QUESTION, 400)
            bm = await Bm25(list(CORPUS.values())).retrieve(QUESTION, 400)
            return ctx, bm
        finally:
            await g.__aexit__(None, None, None)

    ctx, bm = run(go())
    assert ctx.pids[:2] == ["pA", "pB"]  # hop 0 then hop 1, in distance order
    assert "pC" in ctx.pids and ctx.pids.index("pC") > ctx.pids.index("pB")  # hop 2 after hop 1
    assert not ({"d1", "d2", "d3"} & set(ctx.pids))  # pure graph arm carries no lexical distractors
    assert ctx.passages[0].why.startswith("hop0") and ctx.passages[1].why.startswith("hop1")
    assert ctx.trace["no_seeds"] is False and ctx.trace["missing_pids"] == 0
    pb = next(x for x in bm.passages if x.pid == "pB")
    assert pb.score <= 0.0  # no lexical overlap with the question: BM25 has no signal for it, the graph does


def test_budget_cuts_by_distance_and_fill_adds_dense_leftovers_and_flags_fallback(tmp_path):
    async def fill(q):
        return [Passage("d3", "Cooking. Boil water and add salt.", 1.0, "dense"), Passage("pA", "dup", 0.5, "dense")]

    async def go():
        g = await build_graph(tmp_path)
        try:
            tight = await GraphRetriever(g, CORPUS, seeds="bm25").retrieve(QUESTION, 28)  # fits one paragraph
            both = await GraphRetriever(g, CORPUS, seeds="bm25", fill=fill, name="graph+dense").retrieve(QUESTION, 400)
            nothing = await GraphRetriever(g, CORPUS, seeds="bm25", fill=fill).retrieve("zzzz qqqq xxxx", 400)
            return tight, both, nothing
        finally:
            await g.__aexit__(None, None, None)

    tight, both, nothing = run(go())
    assert tight.pids == ["pA"]
    assert both.pids[:3] == ["pA", "pB", "pC"] and both.pids[-1] == "d3" and both.pids.count("pA") == 1
    assert both.trace["fallback"] is False
    assert nothing.pids == ["d3", "pA"] and nothing.trace["fallback"] is True and nothing.trace["no_seeds"] is True


def test_graph_arm_without_seeds_is_empty_not_silently_filled(tmp_path):
    async def go():
        g = await build_graph(tmp_path)
        try:
            return await GraphRetriever(g, CORPUS, seeds="bm25").retrieve("zzzz qqqq xxxx", 400)
        finally:
            await g.__aexit__(None, None, None)

    ctx = run(go())
    assert ctx.passages == [] and ctx.trace["no_seeds"] is True


def test_evidence_pid_missing_from_corpus_is_counted(tmp_path):
    async def go():
        g = await build_graph(tmp_path)
        try:
            partial = {k: v for k, v in CORPUS.items() if k != "pB"}
            return await GraphRetriever(g, partial, seeds="bm25").retrieve(QUESTION, 400)
        finally:
            await g.__aexit__(None, None, None)

    ctx = run(go())
    assert "pB" not in ctx.pids and ctx.trace["missing_pids"] == 1


def test_plain_store_control_matches_graph_order_on_same_facts(tmp_path):
    async def go():
        g = await build_graph(tmp_path)
        try:
            return await g.export_facts()
        finally:
            await g.__aexit__(None, None, None)

    facts = run(go())
    ps = PlainStore(facts, CORPUS)
    assert ps.seeds("Which album titled Green is popular?") == [("album:green", 5.0)]
    ctx = run(ps.retrieve("Which album titled Green is popular?", 400))
    assert ctx.pids[:3] == ["pA", "pB", "pC"] and ctx.passages[1].why.startswith("hop1")
    assert run(ps.retrieve("nothing matches here", 400)).passages == []
