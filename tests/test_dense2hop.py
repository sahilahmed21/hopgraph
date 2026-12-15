"""Dense2Hop (vector baseline with one LLM follow-up query): fusion, cost accounting, empty reply. No network."""
import asyncio

from proveit.pack import Passage
from proveit.retrievers import Dense2Hop

TEXT = {k: f"text of {k} " * 5 for k in ["a1", "a2", "a3", "b1", "b2"]}
# the question ranks a*, the follow-up query ranks b*
RANK = {"q": ["a1", "a2", "a3", "b1", "b2"], "who is X?": ["b1", "b2", "a3", "a2", "a1"]}


class FakeDense:
    async def prepare(self, qs):
        pass

    async def passages(self, query):
        return [Passage(p, TEXT[p], 1 - i / 10, "dense") for i, p in enumerate(RANK[query])]


class FakeGateway:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    async def chat_full(self, provider, system, user, temperature=0.0):
        self.calls.append(user)
        return {"text": self.reply, "usd": 0.0004, "ms": 5.0}


def run(reply, budget=10_000, seeds=2):
    gw = FakeGateway(reply)
    ctx = asyncio.run(Dense2Hop(FakeDense(), gw, object(), seeds=seeds).retrieve("q", budget))
    return ctx, gw


def test_follow_up_query_pulls_up_the_missing_passage():
    ctx, gw = run('"who is X?"\nignored second line', budget=60)  # budget holds 2-3 passages only
    assert "b1" in ctx.pids
    assert ctx.trace == {"follow_up": "who is X?", "empty_follow_up": False}
    assert "[1] text of a1" in gw.calls[0] and "text of a3" not in gw.calls[0]  # only `seeds` passages are shown


def test_cost_of_the_extra_call_is_reported_not_hidden():
    ctx, _ = run("who is X?")
    assert ctx.extra_usd == 0.0004 and ctx.latency_ms > 0


def test_empty_reply_degrades_to_dense_order_and_says_so():
    ctx, _ = run("   ")
    assert ctx.pids == RANK["q"] and ctx.trace["empty_follow_up"] is True


class FakeIndex:
    """a1 mentions entity e; e is also in b2, so a seed `a1` boosts `b2`."""
    async def mentions(self, pids):
        return {"a1": ["e"]} if "a1" in pids else {}

    async def passages(self, eids, cap):
        return {"e": ["a1", "b2"]}


def graph_arm(variant, reply="who is X?"):
    from proveit.dsge import DSGE, DSGE2Hop
    two = Dense2Hop(FakeDense(), FakeGateway(reply), object(), seeds=2)
    return DSGE2Hop(two, DSGE(FakeDense(), FakeIndex(), seeds=2, lam=0.6, hub_cap=10), variant)


def test_dsge_2hop_variants_use_the_follow_up_and_bill_it():
    for v in "AB":
        ctx = asyncio.run(graph_arm(v).retrieve("q", 10_000))
        assert set(ctx.pids) == set(TEXT) and ctx.extra_usd == 0.0004
        assert ctx.trace["follow_up"] == "who is X?" and ctx.trace["variant"] == v


def test_dsge_2hop_empty_follow_up_falls_back_to_plain_graph_ranking():
    from proveit.dsge import DSGE
    ctx = asyncio.run(graph_arm("B", "  ").retrieve("q", 10_000))
    plain = asyncio.run(DSGE(FakeDense(), FakeIndex(), seeds=2, lam=0.6, hub_cap=10).retrieve("q", 10_000))
    assert ctx.pids == plain.pids and ctx.trace["empty_follow_up"] is True


def test_router_sends_comparisons_to_plain_graph_and_the_rest_to_the_follow_up_arm():
    from proveit.dsge import DSGE, DSGERoute
    RANK["Which came first, A or B?"] = RANK["q"]
    arm = DSGERoute(DSGE(FakeDense(), FakeIndex(), seeds=2, lam=0.6, hub_cap=10), graph_arm("B"))
    assert asyncio.run(arm.retrieve("Which came first, A or B?", 10_000)).trace["route"] == "dsge-dict"
    assert asyncio.run(arm.retrieve("q", 10_000)).trace["route"] == "dsge-2hop"
