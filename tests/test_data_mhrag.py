"""MultiHop-RAG loader: deterministic seeded subset under a chunk cap, null and unmatched queries dropped, gold chunks found
by verbatim fact, stratified tune split, same file schema as the other loaders. Synthetic rows only, no network."""
import json

import pytest

from proveit.data_mhrag import build, chunk_article, make_data, qid_of


def article(i, paras=3, words=70):
    body = "\n".join(f"Para {i}-{k} " + " ".join(f"w{i}x{k}x{j}" for j in range(words)) + "." for k in range(paras))
    return {"url": f"http://a/{i}", "source": "Src", "published_at": "2023-10-0%dT12:00:00+00:00" % (i % 9 + 1),
            "title": f"Head {i}", "body": body, "category": "tech", "author": "x"}


def query(i, arts, qtype="inference_query", fact_para=0):
    ev = [{"url": f"http://a/{a}", "fact": f"w{a}x{fact_para}x1 w{a}x{fact_para}x2"} for a in arts]
    return {"query": f"question {i}?", "answer": f"ans{i}", "question_type": qtype, "evidence_list": ev}


ARTS = [article(i) for i in range(12)]
QS = ([query(i, [i % 12, (i + 1) % 12], ["inference_query", "comparison_query", "temporal_query"][i % 3]) for i in range(30)]
      + [{"query": "null q", "answer": "Insufficient information.", "question_type": "null_query", "evidence_list": []},
         {"query": "bad fact", "answer": "x", "question_type": "inference_query",
          "evidence_list": [{"url": "http://a/0", "fact": "text that is nowhere"}]}])


def test_chunks_are_paragraph_aligned_and_carry_source_date_headline():
    cs = chunk_article(article(1, paras=3, words=70))
    assert len(cs) == 3 and all(c["title"] == "Src, 2023-10-02, Head 1" for c in cs)
    assert chunk_article(article(1, paras=3, words=30))[0]["text"].count("Para") == 3
    assert chunk_article(article(1)) == chunk_article(article(1))


def test_deterministic_regardless_of_input_order_and_seed_changes_subset():
    a = build(QS, ARTS, seed=3, max_chunks=24, n_tune=4)
    b = build(list(reversed(QS)), list(reversed(ARTS)), seed=3, max_chunks=24, n_tune=4)
    assert a == b
    assert [q["id"] for q in build(QS, ARTS, seed=4, max_chunks=24, n_tune=4)[0]] != [q["id"] for q in a[0]]


def test_cap_never_exceeded_and_null_and_unmatched_dropped():
    qs, corpus, st = build(QS, ARTS, seed=0, max_chunks=24, n_tune=4)
    assert len(corpus) <= 24 and st["null_dropped"] == 1 and st["unmatched_dropped"] == 1
    assert st["kept"] == len(qs) and st["articles"] * 3 == len(corpus)
    assert all(set(q["gold_pids"]) <= set(q["pids"]) <= {c["pid"] for c in corpus} for q in qs)
    assert "null q" not in {q["question"] for q in qs}


def test_gold_is_the_chunk_holding_the_fact_and_schema():
    qs, corpus, _ = build([query(1, [0, 1], fact_para=1)], ARTS, seed=0, max_chunks=99, n_tune=0)
    q = qs[0]
    texts = {c["pid"]: c["text"] for c in corpus}
    assert q["id"] == qid_of("question 1?") and q["hops"] == 2 and q["type"] == "inference_query"
    assert q["aliases"] == ["ans1"] and q["split"] == "eval"
    assert all("x1x1" in texts[g] for g in q["gold_pids"]) and len(q["pids"]) == 6


def test_tune_split_is_exact_stratified_and_the_rest_is_eval():
    qs, _, _ = build(QS, ARTS, seed=1, max_chunks=99, n_tune=9)
    tune = [q for q in qs if q["split"] == "tune"]
    assert len(tune) == 9 and {q["type"] for q in tune} == {"inference_query", "comparison_query", "temporal_query"}
    assert sum(q["split"] == "eval" for q in qs) == len(qs) - 9


def test_make_data_writes_files_and_manifest(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "MultiHopRAG.json").write_text(json.dumps(QS), encoding="utf-8")
    (raw / "corpus.json").write_text(json.dumps(ARTS), encoding="utf-8")
    m = make_data(raw, tmp_path / "out", seed=0, max_chunks=24, n_tune=4)
    assert m["n_tune"] == 4 and m["n_questions"] == m["n_eval"] + 4 and m["license"] == "ODC-By"
    assert m["selection"]["null_dropped"] == 1 and set(m["raw_sha256"]) == {"MultiHopRAG.json", "corpus.json"}
    assert m == json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    again = make_data(raw, tmp_path / "out2", seed=0, max_chunks=24, n_tune=4)
    assert again["sha256"] == m["sha256"]


def test_cap_too_small_or_too_few_questions_for_tune_fail_clearly():
    with pytest.raises(ValueError, match="cannot take"):
        build(QS, ARTS, seed=0, max_chunks=0, n_tune=4)
    with pytest.raises(ValueError, match="cannot take"):
        build(QS, ARTS, seed=0, max_chunks=6, n_tune=50)
