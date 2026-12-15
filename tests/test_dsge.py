"""DSGE (dense-seeded graph expansion): ordering, gating, hub skip, backend parity, Cypher safety. No network."""
import asyncio
from types import SimpleNamespace

import pytest

from proveit.dsge import DSGE, DictIndex, HydraIndex, lit, valid_id
from proveit.pack import Passage


def run(c):
    return asyncio.run(c)


TEXTS = {k: f"text of {k} " * 5 for k in ["s1", "s2", "n1", "n2", "hub1", "far", "iso"]}
# pid -> entities it mentions
MENT = {"s1": ["e:a", "e:hub"], "s2": ["e:b"], "n1": ["e:a"], "n2": ["e:b", "e:c"], "hub1": ["e:hub"],
        "far": ["e:c"], "iso": []}


class FakeDense:
    """Fixed similarity per pid; passages() is the full ranking, best first (the Dense contract)."""

    def __init__(self, sims):
        self.sims = sims

    async def passages(self, question):
        return [Passage(p, TEXTS[p], s, "dense") for p, s in sorted(self.sims.items(), key=lambda t: -t[1])]


SIMS = {"s1": 0.9, "s2": 0.8, "n1": 0.30, "n2": 0.20, "hub1": 0.25, "far": 0.10, "iso": 0.05}
BUDGET = 10_000


def rows():
    return [(p, e) for p, es in MENT.items() for e in es]


def make(seeds=2, lam=1.0, hub=2, index=None):
    return DSGE(FakeDense(SIMS), index or DictIndex(rows()), seeds=seeds, lam=lam, hub_cap=hub, name="dsge")


def test_lambda_zero_equals_dense_order():
    ctx = run(make(lam=0.0).retrieve("q", BUDGET))
    assert ctx.pids == [p for p, _ in sorted(SIMS.items(), key=lambda t: -t[1])]


def test_neighbour_promoted_by_seed_times_own_similarity():
    ctx = run(make(lam=1.0).retrieve("q", BUDGET))
    # n1 shares e:a with seed s1: boost 0.9*0.30 = 0.27 -> 0.57; hub1 shares e:hub (2 passages, under cap 2):
    # 0.9*0.25 -> 0.475; n2 shares e:b with s2: 0.8*0.2 = 0.16 -> 0.36
    assert ctx.pids[:5] == ["s1", "s2", "n1", "hub1", "n2"]
    score = {p.pid: p.score for p in ctx.passages}
    assert score["n1"] == pytest.approx(0.30 + 0.27)
    assert score["n2"] == pytest.approx(0.20 + 0.16)


def test_hub_entity_skipped_and_counted():
    # e:hub is mentioned by s1 and hub1 (2 passages); cap 1 makes it a hub
    ctx = run(make(lam=1.0, hub=1).retrieve("q", BUDGET))
    assert "e:hub" in ctx.trace["hubs_skipped"]
    score = {p.pid: p.score for p in ctx.passages}
    assert score["hub1"] == pytest.approx(0.25)  # no boost through the hub


def test_path_trace_names_seed_entity_passage():
    ctx = run(make(lam=1.0, hub=5).retrieve("q", BUDGET))
    path = {step["pid"]: step for step in ctx.trace["path"]}
    assert path["n1"] == {"seed_pid": "s1", "entity": "e:a", "pid": "n1"}
    assert any(p.pid == "n1" and "s1" in p.why and "e:a" in p.why for p in ctx.passages)
    assert all(step["pid"] not in ("s1", "s2") for step in ctx.trace["path"])  # seeds are not "added"


def test_budget_and_dedupe():
    ctx = run(make(lam=1.0).retrieve("q", 60))
    assert ctx.tokens <= 60 and len(set(ctx.pids)) == len(ctx.pids)


def test_unknown_pid_in_index_is_ignored():
    idx = DictIndex(rows() + [("ghost", "e:a")])  # in the graph but not in the corpus ranking
    ctx = run(make(lam=1.0, hub=9, index=idx).retrieve("q", BUDGET))
    assert "ghost" not in ctx.pids


def test_dictindex_contract():
    idx = DictIndex(rows())
    assert run(idx.mentions(["s1", "iso", "nope"])) == {"s1": ["e:a", "e:hub"], "iso": [], "nope": []}
    got = run(idx.passages(["e:a", "e:hub", "e:zzz"], cap=1))
    assert got == {"e:a": None, "e:hub": None, "e:zzz": []}  # cap 1: two or more passages -> hub (None)
    assert sorted(run(idx.passages(["e:a"], cap=5))["e:a"]) == ["n1", "s1"]


def test_dictindex_ignores_relation_targets():
    idx = DictIndex([("p1", "relation:abc"), ("p1", "e:a")])
    assert run(idx.mentions(["p1"])) == {"p1": ["e:a"]}


# -- HydraIndex against a fake run_cypher -------------------------------------------------------
def q_limit(q):
    return int(q.rsplit("LIMIT", 1)[1]) if "LIMIT" in q else 10**6


class FakeCypher:
    """Answers the two query shapes HydraIndex sends, from the same MENT table; records every query."""

    def __init__(self):
        self.queries = []

    async def __call__(self, q):
        self.queries.append(q)
        if "v.source_id = '" in q:
            pid = q.split("v.source_id = '")[1].split("'")[0]
            return SimpleNamespace(rows=[{"t": e} for e in MENT.get(pid, [])] + [{"t": "relation:r1"}])
        if "v.target_id = '" in q:
            eid = q.split("v.target_id = '")[1].split("'")[0]
            ps = [p for p, es in MENT.items() if eid in es]
            return SimpleNamespace(rows=[{"s": p} for p in ps][: q_limit(q)])
        raise AssertionError(q)


def test_hydraindex_matches_dictindex_and_scopes_namespace():
    fc = FakeCypher()
    hx, dx = HydraIndex(fc, "full"), DictIndex(rows())
    pids, eids = ["s1", "s2", "iso"], ["e:a", "e:hub", "e:b", "e:zzz"]
    assert run(hx.mentions(pids)) == run(dx.mentions(pids))
    assert run(hx.passages(eids, cap=2)) == run(dx.passages(eids, cap=2))
    assert fc.queries and all("NOT v.ns <> 'full'" in q for q in fc.queries)
    assert not any(" IN " in q for q in fc.queries)  # IN on source_id scans for 8 s on HydraDB


def test_hydraindex_rejects_unsafe_ids_before_any_query():
    fc = FakeCypher()
    hx = HydraIndex(fc, "full")
    for bad in ["", "a\nb", "a\x00b", None]:
        assert not valid_id(bad)
        with pytest.raises(ValueError):
            run(hx.mentions([bad]))
        with pytest.raises(ValueError):
            run(hx.passages([bad], cap=3))
    assert fc.queries == []
    with pytest.raises(ValueError):
        HydraIndex(fc, "bad'ns")


def test_literals_are_escaped_not_injectable():
    assert lit("place:cévennes") == "'place:cévennes'"
    assert lit("x' OR 1=1 //") == "'x\\' OR 1=1 //'"
    assert lit("a\\b") == "'a\\\\b'"


def test_hydraindex_error_propagates():
    async def boom(q):
        raise RuntimeError("hydra down")

    with pytest.raises(RuntimeError):
        run(HydraIndex(boom, "full").mentions(["s1"]))


# -- declared grid and selection rule (ARCHITECTURE D5, D6) ---------------------------------------
def test_grid_is_the_declared_twelve_settings():
    from proveit.dsge import GRID

    assert len(GRID) == 12 and len(set(GRID)) == 12
    assert {s for s, _, _ in GRID} == {3, 5} and {l for _, l, _ in GRID} == {0.3, 0.6, 1.0}
    assert {h for _, _, h in GRID} == {10, 30}


def test_select_max_all_gold_then_smaller_seeds_then_smaller_lambda_then_smaller_hub():
    from proveit.dsge import select

    res = {(5, 0.6, 10): 0.50, (3, 0.3, 10): 0.50, (3, 0.6, 10): 0.50, (3, 0.3, 30): 0.50, (5, 0.3, 10): 0.48}
    assert select(res) == (3, 0.3, 10)
    assert select({(5, 0.3, 10): 0.4, (3, 1.0, 30): 0.41}) == (3, 1.0, 30)


def test_path_never_lists_a_seed_as_an_added_passage():
    rows2 = rows() + [("s2", "e:a")]  # s2 now shares e:a with seed s1: it is a seed, not an expansion
    ctx = run(make(lam=1.0, hub=5, index=DictIndex(rows2)).retrieve("q", BUDGET))
    assert all(step["pid"] not in ("s1", "s2") for step in ctx.trace["path"])
    assert any(step["pid"] == "n1" for step in ctx.trace["path"])


# --- question-to-graph link (bench/prereg-link.md) -------------------------------------------------------------

def _snapshot(tmp_path):
    import json

    rows = [{"kind": "node", "label": "Entity", "props": {"id": "p:a", "name": "Alpha"}},
            {"kind": "node", "label": "Entity", "props": {"id": "p:b", "name": "Beta"}},
            {"kind": "edge", "from_label": "Entity", "to_label": "Entity", "from_id": "p:a", "to_id": "p:b",
             "type": "BORN_IN", "props": {}},
            {"kind": "edge", "from_label": "Entity", "to_label": "Source", "from_id": "p:a", "to_id": "s:1",
             "type": "FROM", "props": {}}]
    p = tmp_path / "snap.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return p


def test_link_items_entity_and_fact_texts(tmp_path):
    from proveit.dsge import link_items

    snap = _snapshot(tmp_path)
    assert link_items(snap, "entity") == [("Alpha", ["p:a"]), ("Beta", ["p:b"])]
    assert link_items(snap, "fact") == [("Alpha born in Beta", ["p:a", "p:b"])]  # the Entity-to-Source edge is dropped
    with pytest.raises(ValueError):
        link_items(snap, "other")


class FakeGateway:
    """embed(): the vector of a text is its one-hot on a fixed vocabulary, so cosines are exact."""
    VOCAB = ["alpha", "beta", "gamma"]

    async def embed(self, provider, texts, persist=True):
        return [[1.0 if w in t.lower() else 0.0 for w in self.VOCAB] for t in texts]


EMB = SimpleNamespace(name="fake", model="fake")


def _link(k, tmp_path=None):
    from proveit.dsge import FactLink

    items = [("Alpha", ["e:alpha"]), ("Beta", ["e:beta"]), ("Gamma", ["e:gamma"])]
    return run(FactLink.build(items, FakeGateway(), EMB, k, cache=(tmp_path / "v.npz") if tmp_path else None))


def test_factlink_returns_top_k_items_by_cosine():
    hits = run(_link(2).top("who is beta?"))
    assert hits[0] == (1.0, ["e:beta"]) and len(hits) == 2
    assert run(_link(0).top("who is beta?")) == []


def test_factlink_cache_is_reused_and_keyed_by_text(tmp_path):
    first = _link(1, tmp_path)
    again = run(__import__("proveit.dsge", fromlist=["FactLink"]).FactLink.build(
        [("Alpha", ["e:alpha"]), ("Beta", ["e:beta"]), ("Gamma", ["e:gamma"])], None, EMB, 1, cache=tmp_path / "v.npz"))
    assert (first.m == again.m).all()  # gateway=None: a rebuild would have crashed, so the cache was used


def test_link_promotes_a_gated_passage_and_k0_is_plain_dsge():
    from proveit.dsge import DSGE, DictIndex

    # 'far' shares no entity with the dense seeds, but the question matches entity e:c, which 'far' mentions.
    link = SimpleNamespace(top=lambda q: _async([(0.9, ["e:c"])]))
    plain = DSGE(FakeDense(SIMS), DictIndex(rows()), seeds=2, lam=1.0, hub_cap=2).retrieve("q", BUDGET)
    linked = DSGE(FakeDense(SIMS), DictIndex(rows()), seeds=2, lam=1.0, hub_cap=2, link=link).retrieve("q", BUDGET)
    pc, lc = run(plain), run(linked)
    why = lambda c, p: next(x.why for x in c.passages if x.pid == p)  # noqa: E731
    assert why(pc, "far") == "dense" and why(lc, "far") == "graph: seed link -e:c-> far"
    p_rank = pc.pids
    nolink = SimpleNamespace(top=lambda q: _async([]))
    assert run(DSGE(FakeDense(SIMS), DictIndex(rows()), seeds=2, lam=1.0, hub_cap=2, link=nolink).retrieve("q", BUDGET)).pids == p_rank


async def _async(v):
    return v
