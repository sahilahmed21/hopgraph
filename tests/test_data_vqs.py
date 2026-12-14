import pytest

from proveit.data_vqs import (CHUNK_CHARS, build_corpus, chunk_text, parse_doc, qid_of, row_id, split_questions,
                              version_key)


def test_version_from_header_then_filename():
    d = parse_doc("docs/pandas/merge/merge_20.md", "# merge\nSource: x\nVersion: 2.0\n\nbody")
    assert (d["project"], d["family"], d["version"]) == ("pandas", "docs/pandas/merge", "2.0")
    d = parse_doc("changelog/docker_compose_releases/docker_compose_2.12.2.md", "# notes")
    assert (d["project"], d["version"]) == ("docker_compose", "2.12.2")
    d = parse_doc("changelog/pandas_whatsnew/whatsnew_0.13.0.md", "# notes")
    assert (d["project"], d["version"]) == ("pandas", "0.13.0")
    d = parse_doc("docs/nvidia_tensorrt-llm/lora/lora_1.1.0rc4.md", "Version: 1.1.0rc4\nx")
    assert d["project"] == "tensorrt-llm"


def test_version_order_numeric_and_words():
    assert sorted(["1.10", "1.2", "1.9.1"], key=version_key) == ["1.2", "1.9.1", "1.10"]
    assert version_key("iron") > version_key("1.2")


def test_chunks_respect_limit_and_keep_all_text():
    text = "\n\n".join(f"para {i} " + "x" * 300 for i in range(20)) + "\n\n" + "\n".join("y" * 100 for _ in range(40))
    cs = chunk_text(text)
    assert all(len(c) <= CHUNK_CHARS + 120 for c in cs)
    assert "".join(cs).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(" ", "")


def test_same_text_in_two_versions_shares_key_but_not_pid():
    shared = "same text " + "s" * 700
    docs = [parse_doc(f"docs/pandas/merge/merge_{v}.md", f"{shared}\n\nnew in {v} " + "n" * 700)
            for v in ("1", "2")]
    rows = build_corpus(docs)
    same = [r for r in rows if r["text"] == shared]
    assert len(same) == 2 and same[0]["key"] == same[1]["key"] and same[0]["pid"] != same[1]["pid"]
    assert {r["version"] for r in same} == {"1", "2"}
    assert all(r["title"].startswith("[pandas | pandas/merge | version ") for r in rows)


def _qs():
    out = []
    for t, texts in (("A", ["a1"] * 4 + ["a2", "a3", "a4", "a5"] * 2), ("B", [f"b{i}" for i in range(12)])):
        seen = {}
        for q in texts:
            seen[q] = seen.get(q, 0) + 1
            out.append({"id": row_id(q, "ans", seen[q]), "group": qid_of(q), "question": q, "answer": "ans", "type": t})
    return out


def test_split_keeps_repeats_together_and_is_deterministic():
    rows = _qs()
    a = split_questions(rows, seed=0, n_dev=8)
    b = split_questions(list(reversed(rows)), seed=0, n_dev=8)
    assert [(r["id"], r["split"]) for r in a] == [(r["id"], r["split"]) for r in b]
    by_group = {}
    for r in a:
        by_group.setdefault(r["group"], set()).add(r["split"])
    assert all(len(s) == 1 for s in by_group.values())
    assert {r["split"] for r in a} == {"dev", "test"}
    assert [r["split"] for r in split_questions(rows, seed=1, n_dev=8)] != [r["split"] for r in a]


def test_split_errors():
    with pytest.raises(ValueError):
        split_questions([], seed=0, n_dev=1)
    with pytest.raises(ValueError):
        split_questions(_qs(), seed=0, n_dev=999)
