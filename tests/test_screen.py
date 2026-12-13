"""Relatives screening: role table, name matching, no user text in Cypher, hop-2 composition, sources, failure handling
and the two new endpoints. Fakes only: no HydraDB."""
import asyncio
import re

from fastapi.testclient import TestClient

from proveit.app import Service, create_app
from proveit.screen import COMPOSE, ROLES, Screener, norm, role
from tests.test_app import CORPUS, EXAMPLES, FakeArm, FakeGateway

PEOPLE = {"person:gerardus": "Gerardus Vossius", "person:dionysius": "Dionysius Vossius", "person:isaac": "Isaac Vossius",
          "person:anna": "Anna", "person:zoë": "Zoë Ångström"}


class Rows:
    def __init__(self, rows):
        self.rows = rows


def edge(rid, t, fa, tb, other, cur=True):
    return {"rid": rid, "t": t, "fa": fa, "tb": tb, "b": other, "bn": PEOPLE.get(other, other), "cur": cur}


# graph: Dionysius CHILD_OF Gerardus; Dionysius SIBLING_OF Isaac; Dionysius OCCUPATION translator (not family)
EDGES = {
    "person:gerardus": [edge("relation:1", "CHILD_OF", "person:dionysius", "person:gerardus", "person:dionysius")],
    "person:dionysius": [edge("relation:1", "CHILD_OF", "person:dionysius", "person:gerardus", "person:gerardus"),
                         edge("relation:2", "SIBLING_OF", "person:dionysius", "person:isaac", "person:isaac"),
                         edge("relation:3", "OCCUPATION", "person:dionysius", "concept:translator", "concept:translator")],
    "person:isaac": [edge("relation:2", "SIBLING_OF", "person:dionysius", "person:isaac", "person:dionysius")],
}
EVIDENCE = {"relation:1": ["p1"], "relation:2": ["p1", "p2"]}


def fake_hydra(sent):
    async def run(q):
        sent.append(q)
        if "RETURN r.sid" in q:
            sid = re.search(r"a\.sid = '([^']*)'", q).group(1)
            return Rows(EDGES.get(sid, []))
        if "(v:Evidence)" in q:
            rid = re.search(r"v\.target_id = '([^']*)'", q).group(1)
            return Rows([{"s": p} for p in EVIDENCE.get(rid, [])])
        if "e.type = 'Person'" in q:
            return Rows([{"sid": s, "name": n} for s, n in PEOPLE.items()])
        raise AssertionError(q)
    return run


def screener(sent=None, **kw):
    return Screener(fake_hydra([] if sent is None else sent), "w2", PEOPLE,
                    {"p1": {"title": "Dionysius Vossius", "text": "Dionysius Vossius was the son of Gerardus Vossius."},
                     "p2": {"title": "Isaac Vossius", "text": "Isaac Vossius, brother of Dionysius Vossius, was a scholar."}}, **kw)


def test_role_depends_on_edge_direction():
    assert role("CHILD_OF", "a", "a") == "parent"   # a is a child of the other end, so the other end is a's parent
    assert role("CHILD_OF", "b", "a") == "child"    # the other end is a child of a
    assert role("PARENT_OF", "a", "a") == "child" and role("PARENT_OF", "b", "a") == "parent"
    assert role("MARRIED", "a", "a") == role("MARRIED", "b", "a") == "spouse"
    assert role("OCCUPATION", "a", "a") is None and role("DIRECTED", "a", "a") is None


def test_every_role_is_a_pair_of_labels_and_compositions_are_unambiguous():
    assert all(len(v) == 2 and all(v) for v in ROLES.values())
    assert COMPOSE[("parent", "parent")] == "grandparent" and COMPOSE[("child", "child")] == "grandchild"
    assert COMPOSE[("child", "parent")] == "co-parent" and COMPOSE[("parent", "child")] == "sibling or half-sibling"


def test_names_match_exactly_ignoring_case_punctuation_and_accents():
    assert norm("Zoë  Ångström!") == "zoe angstrom"
    s = screener()
    assert s.find("gerardus vossius") == ["person:gerardus"] and s.find("Zoe Angstrom") == ["person:zoë"]
    assert s.find("Gerardus Vos") == [] and s.find("") == []  # no fuzzy matching
    assert [x["name"] for x in s.suggest("dion")] == ["Dionysius Vossius"] and s.suggest("d") == []


def test_screen_finds_child_then_sibling_with_path_and_sources():
    out = asyncio.run(screener().screen("person:gerardus"))
    assert out["person"]["name"] == "Gerardus Vossius" and out["ms"] >= 0
    a, b = out["relatives"]
    assert (a["name"], a["role"], a["hops"]) == ("Dionysius Vossius", "child", 1)
    assert a["path"] == [{"from": "Dionysius Vossius", "type": "CHILD_OF", "to": "Gerardus Vossius"}]
    assert [x["pid"] for x in a["sources"]] == ["p1"] and a["sources"][0]["title"] == "Dionysius Vossius"
    assert (b["name"], b["hops"], b["role"]) == ("Isaac Vossius", 2, "child or stepchild")
    assert [x["pid"] for x in b["sources"]] == ["p1", "p2"]  # the first hop's source, then the second hop's new one


def test_a_link_is_confirmed_only_when_one_source_paragraph_names_both_people():
    out = asyncio.run(screener().screen("person:gerardus"))
    assert [r["confirmed"] for r in out["relatives"]] == [True, True] and out["confirmed"] == 2
    # same graph, but the cited paragraph names only one end of the link (a merged entity looks like this)
    s = Screener(fake_hydra([]), "w2", PEOPLE, {"p1": {"title": "x", "text": "Dionysius Vossius was a translator."},
                                                "p2": {"title": "y", "text": "Isaac Vossius was a scholar."}})
    out = asyncio.run(s.screen("person:gerardus"))
    assert [r["confirmed"] for r in out["relatives"]] == [False, False] and out["confirmed"] == 0


def test_confirmed_links_sort_before_unconfirmed_within_a_hop():
    people = {**PEOPLE, "person:merged": "Merged Person"}
    edges = {"person:gerardus": [{**edge("relation:9", "CHILD_OF", "person:merged", "person:gerardus", "person:merged"), "bn": "Merged Person"},
                                 edge("relation:1", "CHILD_OF", "person:dionysius", "person:gerardus", "person:dionysius")]}

    async def run(q):
        if "RETURN r.sid" in q:
            return Rows(edges.get(re.search(r"a\.sid = '([^']*)'", q).group(1), []))
        rid = re.search(r"v\.target_id = '([^']*)'", q).group(1)
        return Rows([{"s": "p1"}] if rid == "relation:1" else [{"s": "p9"}])

    corpus = {"p1": {"title": "t", "text": "Dionysius Vossius was the son of Gerardus Vossius."}, "p9": {"title": "u", "text": "Other."}}
    out = asyncio.run(Screener(run, "w2", people, corpus).screen("person:gerardus"))
    assert [r["name"] for r in out["relatives"][:2]] == ["Dionysius Vossius", "Merged Person"]
    assert [r["confirmed"] for r in out["relatives"][:2]] == [True, False]


def test_non_family_and_non_person_edges_are_ignored_and_dead_ends_are_empty():
    out = asyncio.run(screener().screen("person:dionysius"))
    assert {r["name"] for r in out["relatives"]} == {"Gerardus Vossius", "Isaac Vossius"}  # no translator
    assert asyncio.run(screener().screen("person:anna"))["relatives"] == []


def test_only_validated_ids_reach_cypher_and_the_namespace_is_always_filtered():
    sent = []
    asyncio.run(screener(sent).screen("person:gerardus"))
    assert sent and all("NOT r.ns <> 'w2'" in q or "NOT v.ns <> 'w2'" in q for q in sent)
    sent.clear()
    screener(sent).find("x' OR 1=1 //")  # a typed name is matched in memory and never sent
    assert sent == []
    sent.clear()
    odd = Screener(fake_hydra(sent), "w2", {"p:a'; DROP": "Evil"}, {})
    assert asyncio.run(odd.screen("p:a'; DROP"))["relatives"] == []  # the quote is escaped inside the literal, not closed
    assert sent and all("a.sid = 'p:a\\'; DROP'" in q for q in sent[:1])
    bad = Screener(fake_hydra(sent), "w2", {"bad\nid": "Evil"}, {})  # a non-printable id is refused: fails closed
    assert asyncio.run(bad.screen("bad\nid"))["error"] == "graph read failed"


def test_hydradb_failure_or_timeout_gives_an_empty_result_not_an_error():
    async def boom(q):
        raise RuntimeError("down")

    async def slow(q):
        await asyncio.sleep(1)

    for run, kw in ((boom, {}), (slow, {"timeout": 0.05})):
        out = asyncio.run(Screener(run, "w2", PEOPLE, {}, **kw).screen("person:gerardus"))
        assert out["relatives"] == [] and out["error"] == "graph read failed"


def test_unsafe_namespace_is_refused():
    try:
        Screener(fake_hydra([]), "w2' OR 1=1", PEOPLE, {})
    except ValueError:
        return
    raise AssertionError("must refuse")


def test_build_reads_people_with_one_query():
    sent = []
    s = asyncio.run(Screener.build(fake_hydra(sent), "w2", {}))
    assert len(sent) == 1 and s.people == PEOPLE


def make(screener_=None, **kw):
    svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1", "p2"]), FakeGateway(), reader="r", corpus=CORPUS,
                  examples=EXAMPLES, screener=screener_, screen_examples=["Gerardus Vossius"], **kw)
    return svc, TestClient(create_app(svc, rate_per_min=2))


def test_api_screen_found_not_found_and_disabled():
    _, c = make(screener())
    j = c.post("/api/screen", json={"name": "gerardus vossius"}).json()
    assert j["found"] is True and j["relatives"][0]["role"] == "child" and j["ambiguous"] == []
    j = c.post("/api/screen", json={"name": "Dionysus"}).json()
    assert j == {"found": False, "name": "Dionysus", "suggestions": []}
    assert c.post("/api/screen", json={"name": "a"}).status_code == 422
    assert c.get("/api/screen/suggest", params={"q": "isa"}).json() == [{"sid": "person:isaac", "name": "Isaac Vossius"}]
    m = c.get("/api/meta").json()
    assert m["screen"] is True and m["screen_examples"] == ["Gerardus Vossius"]
    _, off = make(None)
    assert off.post("/api/screen", json={"name": "Gerardus Vossius"}).status_code == 404
    assert off.get("/api/meta").json()["screen"] is False and off.get("/api/screen/suggest", params={"q": "isa"}).json() == []


def test_api_screen_has_its_own_rate_limit_and_does_not_touch_the_question_limit():
    _, c = make(screener())  # rate_per_min=2 questions, 8 screens
    codes = [c.post("/api/screen", json={"name": "Gerardus Vossius"}).status_code for _ in range(9)]
    assert codes == [200] * 8 + [429]
    assert c.post("/api/ask", json={"question": "Who wrote it?"}).status_code == 200


def test_api_retrieve_returns_passages_and_path_without_calling_the_reader():
    class FakeChain:
        async def explain(self, pids, question=""):
            return {"entities": [], "paths": [], "ms": 1.0}

    gw = FakeGateway()
    svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1", "p2"]), gw, reader="r", corpus=CORPUS, examples=EXAMPLES,
                  chain=FakeChain())
    j = TestClient(create_app(svc)).post("/api/retrieve", json={"question": "Who wrote it?"}).json()
    assert [p["pid"] for p in j["passages"]] == ["p1", "p2"] and j["passages"][1]["why"].startswith("graph:")
    assert j["path"][0]["pid"] == "p2" and "chain" in j and gw.calls == 0
