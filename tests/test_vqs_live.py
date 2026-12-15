import asyncio

import numpy as np
import pytest

from proveit import vqs_live

DIM = 16


def row(pid, project, version, text, also=None):
    r = {"pid": pid, "key": f"{project}/{pid}", "family": f"{project}/guide", "project": project,
         "version": version, "title": pid, "text": text}
    if also is not None:
        r["also"] = also
    return r


ROWS = [
    row("a1", "nodejs", "20.0.0", "fetch is experimental in node 20"),
    row("a4", "nodejs", "20.0.0", "the permission model is experimental"),
    row("a2", "nodejs", "22.0.0", "fetch is stable in node 22"),
    row("a3", "nodejs", "22.0.0", "the test runner is stable"),
    row("chg1", "nodejs", "22.0.0", "Stabilised fetch.", also="20.0.0"),
    row("g1", "golang", "1.21", "range over int arrives"),
]


def embed_text(t: str) -> list[float]:
    v = np.zeros(DIM)
    for w in t.lower().split():
        v[hash(w) % DIM] += 1.0
    return v.tolist()


class FakeGw:
    def __init__(self):
        self.prompts = []

    async def embed(self, provider, texts, persist=True):
        return [embed_text(t) for t in texts]

    async def chat_full(self, reader, system, user, temperature=0.0):
        self.prompts.append(user)
        return {"text": "ANSWER [1]", "in_tok": 10, "out_tok": 2, "ms": 3.0, "usd": 0.001}


def vectors():
    return np.asarray([embed_text(r["title"] + ". " + r["text"]) for r in ROWS], dtype=np.float16)


def make(gw=None):
    gw = gw or FakeGw()
    return gw, vqs_live.build_service(ROWS, vectors(), gw, embedder=object(), reader=object(), budget=1000)


def test_slice_roundtrip(tmp_path):
    path = tmp_path / "s.npz"
    vqs_live.save_slice(path, ROWS, vectors())
    rows, vec = vqs_live.load_slice(path)
    assert rows == ROWS and vec.dtype == np.float16 and vec.shape == (len(ROWS), DIM)


def test_load_slice_rejects_mismatched_vectors(tmp_path):
    path = tmp_path / "s.npz"
    vqs_live.save_slice(path, ROWS, vectors()[:-1])
    with pytest.raises(ValueError):
        vqs_live.load_slice(path)


@pytest.mark.parametrize("q,expected", [
    ("What changed in Node.js 99.1?", ["99.1"]),
    ("What changed in Node.js 22.0.0?", []),
    ("What changed in Go 1.99?", ["1.99"]),
    ("Does Node.js 22 ship fetch?", []),          # no dot: not a version claim we can refute
    ("What changed in version 99.1?", []),        # no project named: nothing to check against
    ("Node.js 22.0.0 or 20.0.0, which is newer?", []),
])
def test_unknown_versions(q, expected):
    reg = vqs_live.vqs.registry(ROWS)
    assert vqs_live.unknown_versions(q, reg) == expected


def test_prefix_of_a_known_version_is_not_unknown():
    reg = {"golang": ["1.21.3"]}
    assert vqs_live.unknown_versions("What is new in Go 1.21?", reg) == []


def test_ask_scopes_graph_to_named_version_and_answers_both_sides():
    gw, svc = make()
    out = asyncio.run(svc.ask("Is fetch stable in Node.js 20.0.0?"))
    pids = [p["pid"] for p in out["graph"]["passages"]]
    assert "a1" in pids and "a2" not in pids and "a3" not in pids
    assert out["graph"]["answer"] == "ANSWER [1]" and out["rag"]["answer"] == "ANSWER [1]"


def test_ask_refuses_unknown_version_on_graph_side_without_a_model_call():
    gw, svc = make()
    out = asyncio.run(svc.ask("What changed in Node.js 99.1?"))
    assert out["graph"]["refused"] is True
    assert "99.1" in out["graph"]["answer"] and "20.0.0" in out["graph"]["answer"]
    assert out["graph"]["passages"] == []
    assert len(gw.prompts) == 1          # only the vector side called the reader
    assert out["rag"].get("answer")


def test_graph_side_reports_its_scope_and_refusal_reports_why():
    _, svc = make()
    out = asyncio.run(svc.ask("Is fetch stable in Node.js 20.0.0?"))
    scope = out["graph"]["scope"]
    assert scope["projects"] == ["nodejs"] and scope["versions"] == ["20.0.0"] and scope["scoped"] is True
    assert scope["document_passages"] >= 1 and scope["change_records"] >= 0
    refused = asyncio.run(svc.ask("What changed in Node.js 99.1?"))["graph"]["scope"]
    assert refused["unknown_versions"] == ["99.1"] and refused["projects"] == ["nodejs"]


def test_answer_gets_a_support_check_against_its_passages():
    class Inventing(FakeGw):
        async def chat_full(self, reader, system, user, temperature=0.0):
            return {"text": "It is stable since 99.9.9 via `fetch`.", "in_tok": 1, "out_tok": 1, "ms": 1.0, "usd": 0.0}

    _, svc = make(Inventing())
    side = asyncio.run(svc.ask("Is fetch stable in Node.js 22.0.0?"))["graph"]
    assert side["support"]["missing"] == ["99.9.9"] and side["support"]["found"] == 1


def test_meta_and_examples():
    _, svc = make()
    assert svc.backend == "vqs" and set(svc.corpus) == {r["pid"] for r in ROWS}


def test_fetch_slice_checks_hash_and_scheme(tmp_path):
    import hashlib
    import io
    data = b"slice-bytes"
    ok = hashlib.sha256(data).hexdigest()
    opener = lambda url, timeout=0: io.BytesIO(data)  # noqa: E731
    dest = tmp_path / "s.npz"
    vqs_live.fetch_slice("https://example.com/s.npz", ok, dest, opener=opener)
    assert dest.read_bytes() == data
    with pytest.raises(ValueError, match="sha256"):
        vqs_live.fetch_slice("https://example.com/s.npz", "0" * 64, tmp_path / "bad.npz", opener=opener)
    assert not (tmp_path / "bad.npz").exists()
    with pytest.raises(ValueError, match="https"):
        vqs_live.fetch_slice("http://example.com/s.npz", ok, tmp_path / "h.npz", opener=opener)


def test_live_service_needs_slice_and_key(tmp_path, monkeypatch):
    from proveit import live
    for k in ("VQS_SLICE", "PROVEIT_AZURE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert live.vqs_service() is None
    path = tmp_path / "s.npz"
    vqs_live.save_slice(path, ROWS, vectors())
    monkeypatch.setenv("VQS_SLICE", str(path))
    assert live.vqs_service() is None  # slice but no model key: stay off, never half-configured


def test_series_and_rc_labels_cover_tokens():
    reg = {"nodejs": ["4.x", "11.x"], "tensorrt-llm": ["1.0.0rc5"]}
    assert vqs_live.unknown_versions("What changed in Node.js 4.2.1?", reg) == []
    assert vqs_live.unknown_versions("What changed in Node.js 12.1.0?", reg) == ["12.1.0"]
    assert vqs_live.unknown_versions("What changed in TensorRT-LLM 1.0.0?", reg) == []


def test_selfgraph_gate_matches_rules_gate_and_refuses_via_check_answerable(tmp_path):
    import selfgraph as sg

    reg = vqs_live.vqs.registry(ROWS)
    qs = ["What changed in Node.js 99.1?", "What changed in Node.js 22.0.0?", "What is new in Go 1.21?",
          "Is fetch stable in Node.js 22.0.0 or 20.0.0?"]

    async def run():
        async with sg.SelfGraph(store=sg.SQLiteStore(str(tmp_path / "g.sqlite")), llm=None) as g:
            await vqs_live.vqs.load_graph(g, ROWS)
            switch = vqs_live.SwitchIndex(None)
            switch.graph = g
            return [await vqs_live.guarded(switch, q, reg) for q in qs]

    got = asyncio.run(run())
    assert got[0]["gate"] == "selfgraph" and got[0]["scope"]["unknown_versions"] == ["99.1"]
    assert got[1:] == [None, None, None]                      # `1.21` reaches `1.21` by label, both known versions pass
    assert [bool(vqs_live.refusal(q, reg)) for q in qs] == [True, False, False, False]


def test_guard_falls_back_to_rules_without_a_graph():
    reg = vqs_live.vqs.registry(ROWS)
    out = asyncio.run(vqs_live.guarded(vqs_live.SwitchIndex(None), "What changed in Node.js 99.1?", reg))
    assert out["gate"] == "rules"
