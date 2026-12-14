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
