"""Tests for pack, metrics, baseline retrievers, harness and report (S3)."""
import asyncio
import json

import numpy as np
import pytest

from proveit.gateway import BudgetExceeded, Gateway, Ledger, Price
from proveit.harness import Results, build_prompt, run_eval
from proveit.metrics import em, evidence, f1, mcnemar_exact, normalize, paired_bootstrap, percentile
from proveit.pack import Context, Passage, count_tokens, pack
from proveit.report import build_report
from proveit.retrievers import Bm25, ClosedBook, Dense, Hybrid


def run(c):
    return asyncio.run(c)


# -- pack ---------------------------------------------------------------------------------------
def test_pack_first_fit_dedupe_and_no_truncation():
    ps = [Passage("a", "x" * 40), Passage("b", "y" * 400), Passage("a", "x" * 40), Passage("c", "z" * 40)]
    ctx = pack(ps, 25)  # a=10, b=100 (skipped), a duplicate (skipped), c=10
    assert ctx.pids == ["a", "c"] and ctx.tokens == 20
    assert pack(ps, 0).passages == [] and count_tokens("abcde") == 2


# -- metrics ------------------------------------------------------------------------------------
def test_normalize_em_f1_aliases():
    assert normalize("The Beatles!") == "beatles"
    assert em("the beatles", ["Beatles", "x"]) == 1.0 and em("stones", ["Beatles"]) == 0.0
    assert f1("john smith", ["John Smith"]) == 1.0 and f1("john", ["john smith"]) == pytest.approx(2 / 3)
    assert f1("a b", ["x y", "a b"]) == 1.0 and f1("", [""]) == 1.0 and f1("b", [""]) == 0.0


def test_evidence_recall_and_all_gold():
    assert evidence(["a", "b", "z"], ["a", "b"]) == (1.0, 1)
    assert evidence(["a"], ["a", "b"]) == (0.5, 0)


def test_paired_bootstrap_and_mcnemar_and_percentile():
    a, b = [1.0] * 30, [0.0] * 30
    r = paired_bootstrap(a, b, n=500)
    assert r["diff"] == 1.0 and r["lo"] == 1.0 and r["n"] == 30
    same = paired_bootstrap([0.5, 0.2] * 10, [0.5, 0.2] * 10, n=200)
    assert same["lo"] <= 0 <= same["hi"]
    with pytest.raises(ValueError):
        paired_bootstrap([1.0], [1.0, 2.0])
    assert mcnemar_exact([1, 1, 1, 1, 1, 1, 1, 1, 1, 1], [0] * 10)["p"] == pytest.approx(2 / 1024)
    assert mcnemar_exact([1, 0], [1, 0])["p"] == 1.0
    assert percentile([1, 2, 3, 4], .5) == 2.5


# -- retrievers ---------------------------------------------------------------------------------
CORPUS = [
    {"pid": "p1", "title": "Paris", "text": "Paris is the capital of France."},
    {"pid": "p2", "title": "Berlin", "text": "Berlin is the capital of Germany."},
    {"pid": "p3", "title": "Eiffel", "text": "The Eiffel Tower stands in Paris and was built in 1889."},
    {"pid": "p4", "title": "Bread", "text": "Sourdough bread needs a starter and a long fermentation."},
]


class WordEmbed:
    """Deterministic fake embedder: bag of a fixed vocabulary."""
    name, model, embed_batch, price = "fake", "bag", 100, None
    VOCAB = ["paris", "france", "berlin", "germany", "eiffel", "tower", "bread", "capital"]

    def chat(self, *a):
        raise AssertionError

    def embed(self, texts):
        vs = [[float(w in t.lower()) for w in self.VOCAB] for t in texts]
        return {"vectors": vs, "in_tok": sum(len(t) for t in texts) // 4}


def make_gw(tmp_path, **kw):
    return Gateway(cache_dir=tmp_path / "c", ledger=Ledger(":memory:"), run_id="r", **kw)


def test_bm25_dense_hybrid_rank_and_respect_budget(tmp_path):
    gw = make_gw(tmp_path)
    bm = Bm25(CORPUS)
    dn = run(Dense.build(CORPUS, gw, WordEmbed()))
    hy = Hybrid(bm, dn, depth=4)
    for arm in (bm, dn, hy):
        ctx = run(arm.retrieve("What is the capital of France Paris?", 60))
        assert ctx.pids[0] == "p1" and ctx.tokens <= 60 and len(ctx.pids) == len(set(ctx.pids))
        assert ctx.latency_ms >= 0
    assert run(ClosedBook().retrieve("anything", 100)).passages == []


def test_dense_embedding_cache_means_replay_has_no_api_calls(tmp_path):
    run(Dense.build(CORPUS, make_gw(tmp_path), WordEmbed()))
    gr = make_gw(tmp_path, mode="replay")
    dn = run(Dense.build(CORPUS, gr, WordEmbed()))
    with pytest.raises(Exception):  # an unseen query is a cache miss in replay: no silent fallback
        run(dn.retrieve("never embedded before", 100))


# -- harness + report ---------------------------------------------------------------------------
class Reader:
    """Answers 'Paris' if any passage mentions France's capital, else 'unknown'."""
    name, model, embed_batch = "fake", "reader", 1
    price = Price(1.0, 1.0)

    def __init__(self):
        self.calls = 0

    def chat(self, system, user, schema, temperature):
        self.calls += 1
        assert temperature == 0.0
        return {"text": "Paris" if "Paris is the capital of France" in user else "unknown", "in_tok": 100, "out_tok": 2}

    def embed(self, texts):
        raise AssertionError


QS = [
    {"id": "2hop__1_2", "question": "What is the capital of France Paris?", "aliases": ["Paris"],
     "gold_pids": ["p1"], "hops": 2},
    {"id": "3hop1__3_4", "question": "Where is the Eiffel Tower in Paris and which capital?", "aliases": ["Paris"],
     "gold_pids": ["p1", "p3"], "hops": 3},
]


def test_build_prompt_modes():
    s, u = build_prompt(Context(), "Q?")
    assert "own knowledge" in s and "Passages" not in u
    s, u = build_prompt(Context(passages=[Passage("a", "text a")]), "Q?")
    assert "[1] text a" in u and "Question: Q?" in u


def test_harness_scores_resumes_and_reports(tmp_path):
    gw = make_gw(tmp_path)
    reader = Reader()
    res = Results(":memory:")
    res.start_run("e1", {"budget": 200}, "hash1", None)
    arms = [ClosedBook(), Bm25(CORPUS)]
    st = run(run_eval(QS, arms, gw, reader, res, run_id="e1", budget_tokens=200))
    assert st["written"] == 4 and st["errors"] == 0 and st["status"] == "complete"
    rows = {(q, a): (e, f, rec, ag, tok, usd) for q, a, e, f, rec, ag, tok, usd in res.db.execute(
        "SELECT qid,arm,em,f1,recall,all_gold,tokens,cost_usd FROM answers")}
    assert rows[("2hop__1_2", "closed")][0] == 0.0 and rows[("2hop__1_2", "closed")][4] == 0
    assert rows[("2hop__1_2", "bm25")][0] == 1.0 and rows[("2hop__1_2", "bm25")][3] == 1
    assert rows[("2hop__1_2", "bm25")][5] == pytest.approx(102 / 1e6)
    n = reader.calls
    st2 = run(run_eval(QS, arms, gw, reader, res, run_id="e1", budget_tokens=200))
    assert st2["skipped"] == 4 and st2["written"] == 0 and reader.calls == n
    with pytest.raises(ValueError):
        res.start_run("e1", {}, "OTHER", None)  # refuses to resume on different data
    md = build_report(res.db, "e1", ["closed", "bm25"], {q["id"]: q["hops"] for q in QS}, reference="closed")
    assert "Paired questions: 2" in md and "| bm25 |" in md and "| 3 |" in md


def test_error_rows_are_kept_and_exclude_question_from_all_arms(tmp_path):
    class Boom(Bm25):
        async def retrieve(self, question, budget_tokens):
            if "Eiffel" in question:
                raise RuntimeError("index down")
            return await super().retrieve(question, budget_tokens)

    res = Results(":memory:")
    res.start_run("e2", {}, "h", None)
    st = run(run_eval(QS, [ClosedBook(), Boom(CORPUS)], make_gw(tmp_path), Reader(), res, run_id="e2", budget_tokens=200))
    assert st["errors"] == 1
    assert "RuntimeError: index down" in res.db.execute("SELECT error FROM answers WHERE error IS NOT NULL").fetchone()[0]
    md = build_report(res.db, "e2", ["closed", "bm25"], {q["id"]: q["hops"] for q in QS}, reference="closed")
    assert "Paired questions: 1 (excluded for errors or gaps: 1)" in md
    # error rows are retried on resume, finished rows are not
    st2 = run(run_eval(QS, [ClosedBook(), Bm25(CORPUS)], make_gw(tmp_path), Reader(), res, run_id="e2", budget_tokens=200))
    assert st2["written"] == 1 and st2["skipped"] == 3


def test_budget_exceeded_marks_run_partial_and_resumes(tmp_path):
    res = Results(":memory:")
    res.start_run("e3", {}, "h", None)
    gw = make_gw(tmp_path, cap_usd=0.0001, concurrency=1)  # one call costs 102e-6: second call is refused
    st = run(run_eval(QS, [Bm25(CORPUS)], gw, Reader(), res, run_id="e3", budget_tokens=200, concurrency=1))
    assert st["status"] == "partial" and st["written"] == 1
    gw2 = make_gw(tmp_path)
    st2 = run(run_eval(QS, [Bm25(CORPUS)], gw2, Reader(), res, run_id="e3", budget_tokens=200))
    assert st2["status"] == "complete" and st2["written"] == 1 and st2["skipped"] == 1


def test_prepare_hook_runs_once_before_any_retrieval_and_only_for_pending_questions(tmp_path):
    """Latency fairness: query embeddings are warmed in `prepare`, outside the timed retrieval."""
    events = []

    class Prep(Bm25):
        async def prepare(self, questions):
            events.append(("prepare", [q["question"] for q in questions]))

        async def retrieve(self, question, budget_tokens):
            events.append(("retrieve", question))
            return await super().retrieve(question, budget_tokens)

    res = Results(":memory:")
    res.start_run("e3", {}, "h", None)
    arm = Prep(CORPUS)
    run(run_eval(QS, [arm], make_gw(tmp_path), Reader(), res, run_id="e3", budget_tokens=200))
    assert events[0][0] == "prepare" and len(events[0][1]) == len(QS)
    assert [e[0] for e in events].count("prepare") == 1
    events.clear()
    run(run_eval(QS, [arm], make_gw(tmp_path), Reader(), res, run_id="e3", budget_tokens=200))
    assert events == []  # everything done: nothing pending, so no prepare call and no retrieval


def test_dense_prepare_embeds_all_questions_so_retrieve_needs_no_api_call(tmp_path):
    qs = [{"question": q["question"]} for q in QS]
    run(_prep(tmp_path, qs))
    dn = run(Dense.build(CORPUS, make_gw(tmp_path, mode="replay"), WordEmbed()))  # replay: a cache miss would raise
    for q in QS:
        assert run(dn.retrieve(q["question"], 200)).pids


async def _prep(tmp_path, qs):
    dn = await Dense.build(CORPUS, make_gw(tmp_path), WordEmbed())
    await dn.prepare(qs)
