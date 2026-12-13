"""2WikiMultiHopQA loader: deterministic sample, gold by title, ambiguous-title questions dropped, same file
schema as the MuSiQue loader so ingest, eval and the report work unchanged. Synthetic rows only, no network."""
import json

import pytest

from proveit.data import pid_of
from proveit.data_2wiki import build, make_data


def row(i, qtype="compositional", dup=False, shared=False):
    ctx = [[f"T{i}-{k}", [f"sentence {i} {k} a.", f"sentence {i} {k} b."]] for k in range(10)]
    if shared:
        ctx[9] = ["Shared", ["shared sentence."]]
    if dup:
        ctx[8] = [ctx[7][0], ["another paragraph with the same title."]]
    sf = [[f"T{i}-0", 0], [f"T{i}-1", 1]] + ([[f"T{i}-2", 0], [f"T{i}-3", 0]] if qtype == "bridge_comparison" else [])
    return {"_id": f"id{i:03d}", "type": qtype, "question": f"question {i}?", "answer": f"ans{i}",
            "context": ctx, "supporting_facts": sf}


ROWS = [row(i, shared=True) for i in range(30)] + [row(40, dup=True), row(41, qtype="bridge_comparison")]


def test_deterministic_regardless_of_input_order_and_all_in_eval_split():
    q1, c1 = build(ROWS, 10, seed=3)
    q2, c2 = build(list(reversed(ROWS)), 10, seed=3)
    assert (q1, c1) == (q2, c2) and len(q1) == 10
    assert {q["split"] for q in q1} == {"eval"}
    assert [q["id"] for q in build(ROWS, 10, seed=4)[0]] != [q["id"] for q in q1]


def test_gold_by_title_hops_type_and_schema():
    qs, corpus = build([row(1), row(2, qtype="bridge_comparison")], 2, seed=0)
    q = {x["id"]: x for x in qs}
    g = q["id001"]
    assert g["hops"] == 2 and g["type"] == "compositional" and g["aliases"] == ["ans1"] and g["answer"] == "ans1"
    assert len(g["pids"]) == 10 and len(g["gold_pids"]) == 2
    assert g["gold_pids"][0] == pid_of("T1-0", "sentence 1 0 a. sentence 1 0 b.")
    assert q["id002"]["hops"] == 4 and len(q["id002"]["gold_pids"]) == 4
    assert {c["pid"] for c in corpus} >= set(g["pids"]) and set(corpus[0]) == {"pid", "title", "text"}


def test_shared_paragraphs_are_deduplicated_in_corpus():
    qs, corpus = build(ROWS, 10, seed=0)
    assert sum(c["title"] == "Shared" for c in corpus) == 1
    assert len(corpus) < 10 * 10


def test_question_with_duplicate_context_titles_is_dropped():
    qs, _ = build(ROWS, 31, seed=0)  # 32 rows, one has a duplicate title
    assert "id040" not in {q["id"] for q in qs} and len(qs) == 31
    with pytest.raises(ValueError):
        build(ROWS, 32, seed=0)


def test_make_data_writes_files_and_manifest(tmp_path):
    raw = tmp_path / "raw.jsonl"
    raw.write_text("".join(json.dumps(r) + "\n" for r in ROWS), encoding="utf-8")
    m = make_data(raw, tmp_path / "out", 12, seed=0)
    assert m["n_questions"] == 12 and set(m["sha256"]) == {"questions.jsonl", "corpus.jsonl"} and m["seed"] == 0
    assert m["hops"] and m["types"] and m["dataset"] == "2WikiMultihopQA"
    again = make_data(raw, tmp_path / "out2", 12, seed=0)
    assert again["sha256"] == m["sha256"]


def test_exclude_never_draws_earlier_ids(tmp_path):
    raw = tmp_path / "raw.jsonl"
    raw.write_text("".join(json.dumps(r) + "\n" for r in ROWS), encoding="utf-8")
    first = make_data(raw, tmp_path / "a", 12, seed=0)
    fresh = make_data(raw, tmp_path / "b", 12, seed=0, exclude=[tmp_path / "a" / "questions.jsonl"])
    ids = lambda d: {json.loads(l)["id"] for l in (tmp_path / d / "questions.jsonl").read_text().splitlines()}
    assert not ids("a") & ids("b") and fresh["excluded_ids"] == 12 and "excluded_ids" not in first
