"""Evidence chain (display only): connector choice, namespace filter on MSpaths rows, failure and timeout give an
empty chain, and the API attaches it to the graph side only. Fakes only: no HydraDB."""
import asyncio

from fastapi.testclient import TestClient

from proveit.app import Service, create_app
from proveit.chain import ChainExplainer, endpoints, parse, rank
from proveit.dsge import DictIndex
from tests.test_app import CORPUS, EXAMPLES, FakeArm, FakeGateway


def node(sid, ns="w2"):
    return {"sid": sid, "name": sid.split(":")[1].title(), "type": "Person", "ns": ns}


def rel(a, b, ns="w2", current=True):
    return {"etype": "FATHER_OF", "fa": a, "tb": b, "ns": ns, "is_current": current}


def row(sids, ns="w2", rel_ns=None, current=True):
    return {"path": {"nodes": [node(s, ns) for s in sids],
                     "relationships": [rel(a, b, rel_ns or ns, current) for a, b in zip(sids, sids[1:])]}}


class Rows:
    def __init__(self, rows):
        self.rows = rows


def test_sources_need_two_passages_targets_rank_by_count():
    ments = {"p1": ["e:a", "e:b"], "p2": ["e:b", "e:c"], "p3": ["e:b", "e:a"], "p4": ["e:d"]}
    pids = ["p1", "p2", "p3", "p4"]
    assert endpoints(ments, pids, 6, 24) == (["e:b", "e:a"], ["e:b", "e:a", "e:c", "e:d"])
    assert endpoints(ments, pids, 1, 3) == (["e:b"], ["e:b", "e:a", "e:c"])


def test_parse_keeps_own_namespace_current_relations_and_drops_reverse_duplicates():
    rows = [row(["p:a", "p:b"]), row(["p:b", "p:a"]), row(["p:a", "p:c"], ns="full"),
            row(["p:a", "p:d"], rel_ns="full"), row(["p:a", "p:e"], current=False), {"path": {"nodes": [], "relationships": []}}]
    out = parse(rows, "w2")
    assert len(out) == 1
    assert out[0]["nodes"][0] == {"sid": "p:a", "name": "A", "type": "Person"}
    assert out[0]["rels"] == [{"type": "FATHER_OF", "from": "p:a", "to": "p:b"}]


def test_explain_sends_escaped_ids_and_returns_paths():
    sent = []

    async def run(q):
        sent.append(q)
        return Rows([row(["p:a", "p:b"])])

    idx = DictIndex([("p1", "p:a"), ("p2", "p:a"), ("p2", "o'neil:x")])
    out = asyncio.run(ChainExplainer(run, idx, "w2").explain(["p1", "p2"]))
    assert out["entities"] == ["p:a"] and len(out["paths"]) == 1 and out["ms"] >= 0
    assert len(sent) == 1 and "algo.MSpaths" in sent[0]
    assert "sourceValues: ['p:a']" in sent[0] and "targetValues: ['p:a','o\\'neil:x']" in sent[0]


def test_explain_failure_or_timeout_gives_empty_chain():
    idx = DictIndex([("p1", "p:a"), ("p1", "p:b"), ("p2", "p:a"), ("p2", "p:b")])

    async def boom(q):
        raise RuntimeError("hydra down")

    async def slow(q):
        await asyncio.sleep(1)

    assert asyncio.run(ChainExplainer(boom, idx, "w2").explain(["p1", "p2"]))["paths"] == []
    assert asyncio.run(ChainExplainer(slow, idx, "w2", timeout=0.05).explain(["p1", "p2"]))["paths"] == []


def test_no_query_without_a_shared_entity():
    async def run(q):
        raise AssertionError("must not query")

    out = asyncio.run(ChainExplainer(run, DictIndex([("p1", "p:a")]), "w2").explain(["p1", "p2"]))
    assert out["paths"] == [] and out["entities"] == []


def test_api_attaches_chain_to_graph_side_only():
    class FakeChain:
        async def explain(self, pids, question=""):
            return {"entities": ["p:a"], "paths": [], "ms": 1.0, "pids": pids}

    svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1", "p2"]), FakeGateway(), reader="r", corpus=CORPUS,
                  examples=EXAMPLES, chain=FakeChain())
    c = TestClient(create_app(svc))
    j = c.post("/api/ask", json={"question": "Who wrote it?"}).json()
    assert j["graph"]["chain"]["pids"] == ["p1", "p2"] and "chain" not in j["rag"]
    assert c.get("/api/meta").json()["chain"] is True


def test_rank_puts_question_entities_then_short_paths_first():
    a = {"nodes": [{"name": "X"}, {"name": "Y"}, {"name": "Z"}], "rels": [{}, {}]}
    b = {"nodes": [{"name": "X"}, {"name": "W"}], "rels": [{}]}
    c = {"nodes": [{"name": "Dionysius Vossius"}, {"name": "Dordrecht"}], "rels": [{}]}
    assert rank([a, b, c], "Where was the father of Dionysius Vossius born?") == [c, b, a]
