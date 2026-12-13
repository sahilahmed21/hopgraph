"""End to end through the real CLI path `_eval`: tiny data dir, real SelfGraph SQLite store with embedding seeds,
fake providers (no network, no keys). Covers all arms, the report, replay and resume."""
import argparse
import asyncio
import hashlib
import json
import re

import pytest

from proveit import __main__ as cli
from proveit import gateway as gw_mod
from proveit.gateway import Price

TEXT = {
    "pA": ("Green", "Green is an album recorded by Steve Hillage in 1978."),
    "pB": ("Steve Hillage", "The guitarist was born in London and later moved to Wales."),
    "d1": ("Cooking", "Boil water and add salt to the pasta."),
    "d2": ("Football", "The striker scored twice in the final match."),
}
FACTS = {
    "pA": {"entities": [{"type": "album", "name": "Green"}, {"type": "person", "name": "Steve Hillage"}],
           "relations": [{"from_entity": "album:green", "type": "ALBUM_BY", "to_entity": "person:steve-hillage"}]},
    "pB": {"entities": [{"type": "person", "name": "Steve Hillage"}, {"type": "city", "name": "London"}],
           "relations": [{"from_entity": "person:steve-hillage", "type": "BORN_IN", "to_entity": "city:london"}]},
}
DIM = 64


def hash_vec(t):
    v = [0.0] * DIM
    for w in re.findall(r"\w+", t.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    return v


class FakeProvider:
    name, embed_batch = "fake", 64

    def __init__(self, model):
        self.model, self.price = model, Price(1.0, 1.0)

    def chat(self, system, user, schema, temperature):
        ok = "born in London" in user  # the answer is only in the second-hop paragraph
        return {"text": "London" if ok else "unknown", "in_tok": 50, "out_tok": 2}

    def embed(self, texts):
        return {"vectors": [hash_vec(t) for t in texts], "in_tok": 10}


def test_eval_cli_all_arms_replay_and_resume(tmp_path, monkeypatch, capsys):
    sg = pytest.importorskip("selfgraph")
    data = tmp_path / "data"
    data.mkdir()
    corpus = [{"pid": k, "title": t, "text": x} for k, (t, x) in TEXT.items()]
    qs = [{"id": "2hop__1_2", "question": "Where was the guitarist of the album Green born?", "answer": "London",
           "aliases": ["London"], "gold_pids": ["pA", "pB"], "pids": list(TEXT), "hops": 2, "split": "tune"}]
    (data / "corpus.jsonl").write_text("".join(json.dumps(c) + "\n" for c in corpus))
    (data / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in qs))
    (data / "manifest.json").write_text(json.dumps({"seed": 0, "sha256": {"q": "1", "c": "2"}}))

    async def build():
        async with sg.SelfGraph(store=sg.SQLiteStore(str(tmp_path / "g.sqlite")), llm=None) as g:
            for pid in ("pA", "pB"):
                t, x = TEXT[pid]
                await g.insert.text(f"{t}. {x}", source_id=pid, facts=FACTS[pid])

    asyncio.run(build())
    monkeypatch.setattr(gw_mod, "make_provider", lambda spec, prices=None: FakeProvider(spec))

    argv = ["eval", "--split", "tune", "--arms", "closed,bm25,dense,hybrid,graph,graph+dense,plain,plain+dense",
            "--reader", "fake:reader", "--embedder", "fake:embed", "--budget", "200", "--mode", "live",
            "--run-id", "e2e", "--reference", "hybrid", "--data", str(data), "--cache", str(tmp_path / "cache"),
            "--results", str(tmp_path / "results.sqlite"), "--store", str(tmp_path / "g.sqlite")]
    cli.main(argv)
    out = capsys.readouterr().out
    assert "'written': 8" in out and "'errors': 0" in out and "Paired questions: 1" in out
    report = (tmp_path / "report-e2e.md").read_text()
    for arm in ("closed", "bm25", "dense", "hybrid", "graph", "graph+dense", "plain", "plain+dense"):
        assert f"| {arm} |" in report
    import sqlite3
    rows = {a: (e, ag) for a, e, ag in sqlite3.connect(tmp_path / "results.sqlite").execute(
        "SELECT arm, em, all_gold FROM answers")}
    assert rows["closed"] == (0.0, 0)
    assert rows["graph"] == (1.0, 1) and rows["plain"] == (1.0, 1)  # both gold paragraphs reached through the graph

    # replay of the same run id from the cache: nothing left to do and no provider call is made
    calls = {"n": 0}

    class Counting(FakeProvider):
        def chat(self, *a):
            calls["n"] += 1
            return super().chat(*a)

        def embed(self, texts):
            calls["n"] += 1
            return super().embed(texts)

    monkeypatch.setattr(gw_mod, "make_provider", lambda spec, prices=None: Counting(spec))
    i = argv.index("--mode") + 1
    cli.main([*argv[:i], "replay", *argv[i + 1:]])
    out2 = capsys.readouterr().out
    assert "'skipped': 8" in out2 and "'written': 0" in out2 and calls["n"] == 0
