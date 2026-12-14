"""POST /api/diff: two document versions in, sections added, removed and changed plus SelfGraph source_diff out.
No model, no HydraDB; the route has its own rate limit and size cap."""
from fastapi.testclient import TestClient

from proveit.app import Service, create_app
from proveit.versiondiff import MAX_BYTES
from tests.test_app import CORPUS, EXAMPLES, FakeArm, FakeGateway

OLD = "# T\nx\n## A\none\n"
NEW = "# T\nx\n## A\ntwo\n## B\nnew\n"


def client(limit=10):
    svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1"]), FakeGateway(), reader="r", corpus=CORPUS,
                  examples=EXAMPLES, budget=1000)
    return TestClient(create_app(svc, rate_per_min=limit))


def test_diff_returns_sections_and_source_diff():
    r = client().post("/api/diff", json={"old": OLD, "new": NEW})
    assert r.status_code == 200
    j = r.json()
    assert j["added"] == ["b"] and j["changed"] == ["a"] and j["removed"] == []
    assert j["source_diff"]["added"] == 3 and j["store"] == "selfgraph-sqlite"


def test_diff_makes_no_model_call():
    svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1"]), FakeGateway(), reader="r", corpus=CORPUS,
                  examples=EXAMPLES, budget=1000)
    TestClient(create_app(svc)).post("/api/diff", json={"old": OLD, "new": NEW})
    assert svc.gw.calls == 0


def test_diff_rejects_empty_and_oversized():
    c = client()
    assert c.post("/api/diff", json={"old": " ", "new": NEW}).status_code == 422
    assert c.post("/api/diff", json={"old": "x" * (MAX_BYTES + 1), "new": NEW}).status_code == 413


def test_diff_is_rate_limited_per_client():
    c = client(limit=1)  # diff allows 4x the model limit, like screening
    codes = [c.post("/api/diff", json={"old": OLD, "new": NEW}).status_code for _ in range(6)]
    assert codes[:4] == [200] * 4 and 429 in codes[4:]


def test_diff_refuses_when_too_many_comparisons_are_already_running(monkeypatch):
    import asyncio

    from proveit import versiondiff

    gate = asyncio.Event()

    async def slow(old, new):
        await gate.wait()
        return {"added": [], "removed": [], "changed": [], "source_diff": {}, "store": "x"}

    monkeypatch.setattr(versiondiff, "compare", slow)
    import httpx

    from proveit.app import create_app

    svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1"]), FakeGateway(), reader="r", corpus=CORPUS, examples=EXAMPLES, budget=1000)
    app = create_app(svc, rate_per_min=100, max_diffs=1)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            first = asyncio.create_task(c.post("/api/diff", json={"old": OLD, "new": NEW}))
            await asyncio.sleep(0.05)
            second = await c.post("/api/diff", json={"old": OLD, "new": NEW})
            gate.set()
            return (await first).status_code, second.status_code

    assert asyncio.run(go()) == (200, 503)


def test_diff_too_many_sections_is_a_client_error_not_a_crash():
    r = client().post("/api/diff", json={"old": "# a\n" * 6000, "new": NEW})
    assert r.status_code == 422


def test_diff_rejects_a_huge_body_before_parsing_it():
    r = client().post("/api/diff", content=b'{"old":"' + b"x" * 2_000_000 + b'","new":"y"}', headers={"content-type": "application/json"})
    assert r.status_code == 413
