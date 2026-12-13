import json

import pytest

from proveit.data import build, hops_of, make_data, pid_of


def row(i, answerable=True, shared=False):
    paras = [{"idx": k, "title": f"T{i}-{k}", "paragraph_text": f"text {i} {k}", "is_supporting": k < 2}
             for k in range(4)]
    if shared:  # same paragraph appears in two questions
        paras[3] = {"idx": 3, "title": "Shared", "paragraph_text": "shared text", "is_supporting": False}
    return {"id": f"{2 + i % 3}hop__{i}_{i + 1}", "question": f"q{i}?", "answer": f"a{i}",
            "answer_aliases": [f"alias{i}", f"a{i}"], "answerable": answerable, "paragraphs": paras}


ROWS = [row(i, shared=True) for i in range(20)] + [row(99, answerable=False)]


def test_split_sizes_disjoint_and_deterministic():
    q1, c1 = build(ROWS, 5, 8, seed=1)
    q2, c2 = build(list(reversed(ROWS)), 5, 8, seed=1)
    assert (q1, c1) == (q2, c2)  # input order does not matter
    assert sum(q["split"] == "tune" for q in q1) == 5 and sum(q["split"] == "eval" for q in q1) == 8
    assert len({q["id"] for q in q1}) == 13
    q3, _ = build(ROWS, 5, 8, seed=2)
    assert [q["id"] for q in q3] != [q["id"] for q in q1]


def test_unanswerable_excluded_and_too_many_rejected():
    q, _ = build(ROWS, 10, 10, seed=0)
    assert all(not x["id"].endswith("99_100") for x in q)
    with pytest.raises(ValueError):
        build(ROWS, 15, 6, seed=0)  # only 20 answerable


def test_corpus_dedupes_and_gold_subset():
    q, c = build(ROWS, 5, 15, seed=0)
    pids = [x["pid"] for x in c]
    assert len(pids) == len(set(pids))
    assert sum(x["title"] == "Shared" for x in c) == 1
    assert all(set(x["gold_pids"]) <= set(pids) and set(x["pids"]) <= set(pids) for x in q)
    assert all(len(x["gold_pids"]) == 2 and len(x["pids"]) == 4 for x in q)


def test_aliases_include_answer_and_hops_parse():
    q, _ = build(ROWS, 1, 1, seed=0)
    assert q[0]["answer"] in q[0]["aliases"] and len(q[0]["aliases"]) == len(set(q[0]["aliases"]))
    assert hops_of("3hop1__1_2") == 3 and hops_of("4hop2__1_2") == 4


def test_pid_depends_on_title_and_text():
    assert pid_of("a", "b") != pid_of("ab", "") and pid_of("a", "b") == pid_of("a", "b")


def test_make_data_writes_stable_hashes(tmp_path):
    raw = tmp_path / "raw.jsonl"
    raw.write_text("".join(json.dumps(r) + "\n" for r in ROWS), encoding="utf-8")
    m1 = make_data(raw, tmp_path / "o1", 3, 5, 7)
    m2 = make_data(raw, tmp_path / "o2", 3, 5, 7)
    assert m1 == m2 and m1["n_questions"] == 8
    assert (tmp_path / "o1" / "corpus.jsonl").read_bytes() == (tmp_path / "o2" / "corpus.jsonl").read_bytes()
    assert m1["sha256"].keys() == {"questions.jsonl", "corpus.jsonl"}
