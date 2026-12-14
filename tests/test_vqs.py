import asyncio

import numpy as np

from proveit import vqs
from proveit.retrievers import Bm25


def row(pid, project, family, version, text, key=None):
    return {"pid": pid, "title": f"[{project} | {family.split('/', 1)[1]} | version {version}]", "text": text,
            "project": project, "family": family, "version": version, "key": key or pid}


ROWS = [
    row("a1", "numpy", "docs/numpy_reference", "1.0", "ufunc alpha is slow\nshared line"),
    row("a2", "numpy", "docs/numpy_reference", "1.1", "ufunc alpha is fast\nshared line"),
    row("a3", "numpy", "docs/numpy_reference", "2.0", "ufunc alpha is gone\nshared line"),
    row("b1", "pandas", "docs/pandas_reference", "2.0", "frame beta"),
    row("c1", "docker_compose", "docs/docker_compose_reference", "v2.1", "up command"),
    row("d1", "docker_engine", "docs/docker_engine_reference", "24.0", "run command"),
]
REG = vqs.registry(ROWS)


def test_registry_orders_versions():
    assert REG["numpy"] == ["1.0", "1.1", "2.0"]


def test_parse_question():
    assert vqs.parse_question("What changed in NumPy 1.1?", REG) == ({"numpy"}, {"1.1"})
    p, v = vqs.parse_question("In Docker Compose v2.1 what does up do?", REG)
    assert p == {"docker_compose"} and v == {"2.1"}
    assert vqs.parse_question("who wrote this", REG) == (set(), set())
    assert vqs.parse_question("numpy 9.9", REG) == ({"numpy"}, set())  # unknown version is not scoped


def test_listing_intent():
    assert vqs.is_listing("Which versions of numpy exist?")
    assert not vqs.is_listing("What does ufunc do?")


def test_diff_hunks_and_batches():
    hs = vqs.diff_hunks(ROWS)
    assert [(h["v0"], h["v1"]) for h in hs] == [("1.0", "1.1"), ("1.1", "2.0")]
    assert "slow" in hs[0]["old"] and "fast" in hs[0]["new"]
    bs = vqs.batches(hs)
    assert len(bs) == 2  # different version pairs never share a batch


def test_parse_reply_and_change_rows():
    hs = vqs.diff_hunks(ROWS)
    assert vqs.parse_reply('x ["a", "b"] y', 2) == ["a", "b"]
    assert vqs.parse_reply('["a"]', 2) is None
    assert vqs.parse_reply("nope", 1) is None
    out = vqs.change_rows(hs, ["alpha got faster", "no substantive change"])
    assert len(out) == 1 and out[0]["pid"].startswith("chg") and "1.0 and version 1.1" in out[0]["text"]
    assert vqs.registry([*ROWS, *out]) == REG  # change rows never enter the registry


def test_meta_scope_and_scoped_retrieval():
    class Gw:
        async def embed(self, emb, texts):
            return [np.ones(4, dtype=np.float32) for _ in texts]

    class D:
        gw, emb = Gw(), None
        m = np.ones((len(ROWS), 4), dtype=np.float32) / 2

    s = vqs.Scoped("vfilter", Bm25(ROWS), D(), ROWS, REG, vqs.meta_scope(ROWS))
    ctx = asyncio.run(s.retrieve("What changed in numpy 1.1 ufunc?", 1500))
    assert set(ctx.pids) <= {"a1", "a2", "a3"} and ctx.trace["scoped"]
    ctx = asyncio.run(s.retrieve("Which versions of numpy exist?", 1500))
    assert ctx.pids[0] == "registry:numpy"
    ctx = asyncio.run(s.retrieve("something unscoped about frame beta", 1500))
    assert not ctx.trace["scoped"] and "b1" in ctx.pids


def test_graph_scope_matches_meta_scope_on_fake_index():
    pairs = vqs.evidence_pairs(ROWS)
    by: dict = {}
    for pid, e in pairs:
        by.setdefault(e, []).append(pid)

    class Idx:
        async def passages(self, eids, cap):
            return {e: by.get(e, []) for e in eids}

    g = vqs.graph_scope(Idx(), REG, vqs.graph_sources(ROWS)[1])
    got = asyncio.run(g({"numpy"}, set()))
    assert got == {"a1", "a2", "a3"}
    assert asyncio.run(g({"numpy"}, {"1.1"})) == got  # fewer than 3 pids in the version: falls back to the project
    assert asyncio.run(vqs.meta_scope(ROWS)({"numpy"}, {"1.1"})) == got
    assert len(vqs.graph_sources(ROWS)[0]) == 6
    assert asyncio.run(vqs.verify_graph(Idx(), ROWS))["mismatched"] == {}


def test_eval_helpers_and_report():
    import sqlite3

    from proveit import vqs_eval as ev

    assert ev.yn_check("Yes, it does.", "yes it is") is True
    assert ev.yn_check("No.", "Yes") is False
    assert ev.yn_check("3.1 added x", "anything") is None
    assert ev.parse_judge("INCORRECT") == 0 and ev.parse_judge(" correct.") == 1 and ev.parse_judge("hm") is None
    db = sqlite3.connect(":memory:")
    db.executescript(ev.DDL)
    for i in range(6):
        for arm, ok in (("naive", i % 2), ("graph", 1)):
            db.execute("INSERT INTO vqs_answers VALUES ('r',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (f"q{i}", arm, "Change Retrieval (e)", f"g{i // 2}", f"text {i}", '["a"]', 100, 5.0, 900.0, "x",
                        ok, "code", 0.001, 0.0, None))
    txt = ev.build_report(db, "r", "naive")
    assert "graph minus naive: +0.500" in txt and "H3'" not in txt
