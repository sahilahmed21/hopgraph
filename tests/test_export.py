"""Static export: page files, config with recorded answers, a failed question is reported not fatal. CORS only for the
named origin. No network: the HTTP read is faked."""
import json

from fastapi.testclient import TestClient

from proveit import export
from proveit.app import Service, create_app
from tests.test_app import CORPUS, EXAMPLES, FakeArm, FakeGateway


def cfg_screens(tmp_path):
    return json.loads((tmp_path / "site" / "config.json").read_text(encoding="utf-8"))["screens"]


def test_export_writes_page_and_recorded_answers(tmp_path, monkeypatch):
    def fake(url, body=None, timeout=90):
        if url.endswith("/api/meta"):
            return {"backend": "hydradb", "passages": 2, "chain": True, "screen": True, "screen_examples": ["Ann Lee", "Gone"]}
        if url.endswith("/api/screen"):
            if body["name"] == "Gone":
                raise OSError("down")
            return {"found": True, "person": {"name": body["name"]}, "relatives": []}
        if url.endswith("/api/examples"):
            return [{"id": "q1", "question": "Who? "}, {"id": "q2", "question": "Bad"}]
        if body["question"] == "Bad":
            raise OSError("boom")
        return {"question": body["question"], "rag": {}, "graph": {"chain": {"paths": [{"nodes": []}]}}, "cost_usd": 0}

    monkeypatch.setattr(export, "_get", fake)
    rep = export.export_static("http://x/", tmp_path / "site", "https://live.example/")
    cfg = json.loads((tmp_path / "site" / "config.json").read_text(encoding="utf-8"))
    assert rep["answers"] == 1 and rep["chains"] == 1 and rep["failed"] and rep["failed"][0].startswith("q2")
    assert rep["screens"] == 1 and set(cfg_screens(tmp_path)) == {"ann lee"} and any(f.startswith("screen Gone") for f in rep["failed"])
    assert set(cfg["answers"]) == {"Who?"} and cfg["live_api"] == "https://live.example" and cfg["meta"]["backend"] == "hydradb"
    assert (tmp_path / "site" / "index.html").exists() and (tmp_path / "site" / "static" / "app.js").exists()
    assert 'src="static/app.js"' in (tmp_path / "site" / "index.html").read_text(encoding="utf-8")


def test_cors_allows_only_named_origin():
    svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1", "p2"]), FakeGateway(), reader="r", corpus=CORPUS,
                  examples=EXAMPLES)
    c = TestClient(create_app(svc, cors_origins=("https://me.github.io",)))
    ok = c.get("/api/meta", headers={"origin": "https://me.github.io"})
    bad = c.get("/api/meta", headers={"origin": "https://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "https://me.github.io"
    assert "access-control-allow-origin" not in bad.headers
    assert "access-control-allow-origin" not in TestClient(create_app(svc)).get("/api/meta", headers={"origin": "https://me.github.io"}).headers
