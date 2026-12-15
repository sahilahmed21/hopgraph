"""The free-host entrypoint: static page, /api/diff and health, with Q&A cleanly unavailable until a model and a graph
are configured. No HydraDB, no network."""
import os

from fastapi.testclient import TestClient

from proveit.live import build_app


def test_serves_page_health_and_diff_without_any_backend():
    c = TestClient(build_app(hydra_ready=lambda: _ok(False)))
    assert c.get("/healthz").json() == {"ok": True}
    assert "HopGraph" in c.get("/").text
    r = c.post("/api/diff", json={"old": "# A\nx\n", "new": "# A\ny\n"})
    assert r.status_code == 200 and r.json()["changed"] == ["a"]


async def _ok(v):
    return v


def test_readyz_reports_hydradb_state():
    assert TestClient(build_app(hydra_ready=lambda: _ok(False))).get("/readyz").status_code == 503
    assert TestClient(build_app(hydra_ready=lambda: _ok(True))).get("/readyz").status_code == 200


def test_ask_is_unavailable_not_a_crash_when_no_model_is_configured():
    r = TestClient(build_app(hydra_ready=lambda: _ok(True))).post("/api/ask", json={"question": "What changed in tls?"})
    assert r.status_code == 503


def test_cors_origin_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("DEMO_WEB_ORIGIN", "https://example.github.io")
    c = TestClient(build_app(hydra_ready=lambda: _ok(True)))
    r = c.options("/api/diff", headers={"Origin": "https://example.github.io", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "https://example.github.io"
    monkeypatch.delenv("DEMO_WEB_ORIGIN")
    assert os.environ.get("DEMO_WEB_ORIGIN") is None


def test_rate_limit_keys_on_the_proxy_appended_client_ip_not_a_spoofed_one():
    c = TestClient(build_app(hydra_ready=lambda: _ok(True)))
    body = {"old": "# A\nx\n", "new": "# A\ny\n"}
    codes = [c.post("/api/diff", json=body, headers={"x-forwarded-for": f"{i}.{i}.{i}.{i}, 9.9.9.9"}).status_code for i in range(50)]
    assert 429 in codes  # every request ends in the same real client 9.9.9.9, so fake leftmost entries do not help


def test_upgrade_analyze_validates_and_returns_the_analysis(monkeypatch):
    from proveit.upgrade import analyze as ua
    monkeypatch.setattr(ua, "analyze", lambda url, http: {"repo": "o/r", "number": 1, "bumped": [], "detected": []})
    c = TestClient(build_app(hydra_ready=lambda: _ok(False)))
    assert c.post("/api/upgrade/analyze", json={"url": "https://evil.example/o/r/pull/1"}).status_code == 400
    assert c.post("/api/upgrade/analyze", content=b"not json").status_code == 400
    ok = c.post("/api/upgrade/analyze", json={"url": "https://github.com/o/r/pull/1"})
    assert ok.status_code == 200 and ok.json()["repo"] == "o/r" and ok.headers["cache-control"] == "no-store"


def test_upgrade_analyze_rate_limited_and_rejection_is_422(monkeypatch):
    from proveit.upgrade import analyze as ua
    monkeypatch.setenv("UPGRADE_RATE_PER_MIN", "2")

    def boom(url, http):
        raise ua.Rejected("GitHub cannot show this PR")
    monkeypatch.setattr(ua, "analyze", boom)
    c = TestClient(build_app(hydra_ready=lambda: _ok(False)))
    body = {"url": "https://github.com/o/r/pull/1"}
    assert c.post("/api/upgrade/analyze", json=body).status_code == 422
    assert c.post("/api/upgrade/analyze", json=body).status_code == 422
    assert c.post("/api/upgrade/analyze", json=body).status_code == 429


def test_upgrade_gate_stays_closed_until_the_worker_finishes(monkeypatch):
    import threading

    from proveit.upgrade import analyze as ua
    release = threading.Event()

    def slow(url, http):
        release.wait(5)
        return {"repo": "o/r", "number": 1, "bumped": [], "detected": []}
    monkeypatch.setattr(ua, "analyze", slow)
    import proveit.live as live
    c = TestClient(build_app(hydra_ready=lambda: _ok(False)))
    body = {"url": "https://github.com/o/r/pull/1"}
    t = threading.Thread(target=lambda: c.post("/api/upgrade/analyze", json=body))
    t.start()
    import time
    time.sleep(0.4)
    assert c.post("/api/upgrade/analyze", json=body).status_code == 503  # second request is refused while the first still runs
    release.set(); t.join()
    assert c.post("/api/upgrade/analyze", json=body).status_code == 200
