import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from proveit.demo_release import build_release, load_recorded_cases
from proveit.harness import Results


@pytest.fixture
def release_inputs(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    question = {"id": "q1", "question": "</script> What is the answer?", "gold_pids": ["one", "two"], "split": "eval"}
    sources = [{"pid": pid, "title": pid, "text": "Raw source text"} for pid in ("one", "two")]
    hashes = {}
    for name, rows in (("questions.jsonl", [question]), ("corpus.jsonl", sources)):
        raw = "".join(json.dumps(row) + "\n" for row in rows).encode()
        (data / name).write_bytes(raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()
    manifest = json.dumps({"dataset": "Fixture", "split_source": "dev", "sha256": hashes})
    (data / "manifest.json").write_text(manifest)
    pin = tmp_path / "manifest.json"
    pin.write_text(manifest)
    selection = tmp_path / "cases.json"
    selection.write_text(json.dumps({
        "run_id": "recorded", "default_case_id": "test", "reports": {},
        "cases": [{"id": "test", "qid": "q1", "label": "Graph win", "note": "Test case",
                   "expected": [0, 1, 0, 1], "default_source": "two"}],
    }))
    db = tmp_path / "results.sqlite"
    results = Results(db)
    fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    results.start_run("recorded", {"mode": "replay", "split": "eval", "budget": 1000}, fingerprint, None)
    results.put("recorded", "q1", "dense", answer="first", pids_json='["one"]', all_gold=0, em=0)
    results.put("recorded", "q1", "dsge", answer="second", pids_json='["one","two"]', all_gold=1, em=1)
    results.set_status("recorded", "complete")
    results.db.close()
    return db, data, selection, pin


def test_build_uses_recorded_rows_and_is_deterministic(tmp_path, release_inputs):
    bundle = load_recorded_cases(*release_inputs)
    assert bundle["cases"][0]["arms"]["dsge"]["pids"] == ["one", "two"]
    first, second = tmp_path / "first", tmp_path / "second"
    assert build_release(bundle, first) == build_release(bundle, second, previous=first)
    html = (first / "index.html").read_text(encoding="utf-8")
    assert "\\u003c/script>" in html and "Raw source text" not in html
    assert '"live_api":null' in html
    assert sorted(p.name for p in (first / "static").iterdir()) == sorted(p.name for p in (second / "static").iterdir())
    with pytest.raises(ValueError, match="already exists"):
        build_release(bundle, first)


@pytest.mark.parametrize("change, message", [
    ("DELETE FROM answers WHERE arm='dsge'", "two successful"),
    ("UPDATE runs SET status='running'", "incomplete"),
    ("UPDATE answers SET pids_json='[\"one\",\"two\",\"unknown\"]' WHERE arm='dsge'", "unknown passages"),
    ("UPDATE answers SET all_gold=1 WHERE arm='dense'", "coverage disagrees"),
])
def test_rejects_invalid_replay(release_inputs, change, message):
    db = sqlite3.connect(release_inputs[0])
    db.execute(change)
    db.commit()
    db.close()
    with pytest.raises(ValueError, match=message):
        load_recorded_cases(*release_inputs)


def test_rejects_modified_corpus(release_inputs):
    source = Path(release_inputs[1]) / "corpus.jsonl"
    source.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="does not match"):
        load_recorded_cases(*release_inputs)


def test_docs_case_is_consistent(tmp_path):
    import json
    from pathlib import Path

    from proveit.demo_release import load_docs_case
    path = Path("bench/case-docs-version.json")
    case = load_docs_case(path)
    assert set(case["gold_pids"]) <= set(case["arms"]["dsge"]["pids"])
    assert not set(case["gold_pids"]) & set(case["arms"]["dense"]["pids"])
    bad = json.loads(path.read_text(encoding="utf-8"))
    bad["gold_pids"] = [bad["arms"]["dense"]["pids"][0]]
    bad["default_source"] = bad["gold_pids"][0]
    (tmp_path / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        load_docs_case(tmp_path / "bad.json")
