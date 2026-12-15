import asyncio
import json
import threading
import time

import pytest
from pydantic import BaseModel

from proveit.gateway import (BudgetExceeded, CacheMiss, ConfigError, Gateway, Ledger, Price, ProviderError,
                             SchemaError)
from proveit.gateway.providers import AzureOpenAI, Gemini, make_provider


class Out(BaseModel):
    answer: str


class Fake:
    name, model, embed_batch = "fake", "m1", 2

    def __init__(self, replies=None, price=Price(1.0, 2.0)):
        self.price = price
        self.replies = list(replies or [])
        self.calls = 0
        self.embeds = []

    def chat(self, system, user, schema, temperature):
        self.calls += 1
        r = self.replies.pop(0) if self.replies else {"text": json.dumps({"answer": "x"}), "in_tok": 100, "out_tok": 10}
        if isinstance(r, Exception):
            raise r
        return r

    def embed(self, texts):
        self.calls += 1
        self.embeds.append(list(texts))
        return {"vectors": [[float(len(t)), 1.0] for t in texts], "in_tok": 40}


def gw(tmp_path, **kw):
    sleeps = []

    async def sleep(s):
        sleeps.append(s)

    kw.setdefault("mode", "live")
    kw.setdefault("backoff_base", 1.0)
    kw.setdefault("max_retries", 5)
    g = Gateway(cache_dir=tmp_path / "c", ledger=Ledger(":memory:"), run_id="r1", sleep=sleep, rng=lambda: 0.5, **kw)
    return g, sleeps


def run(coro):
    return asyncio.run(coro)


def test_cache_hit_skips_provider_and_replay_works(tmp_path):
    g, _ = gw(tmp_path)
    p = Fake()
    a = run(g.generate(p, "s", "u", Out))
    b = run(g.generate(p, "s", "u", Out))
    assert a == b and p.calls == 1
    g2, _ = gw(tmp_path, mode="replay")
    assert run(g2.generate(p, "s", "u", Out)) == a and p.calls == 1
    with pytest.raises(CacheMiss):
        run(g2.generate(p, "s", "different", Out))


def test_fresh_ignores_cache_but_rewrites_it(tmp_path):
    g, _ = gw(tmp_path)
    p = Fake()
    run(g.chat(p, "s", "u"))
    gf, _ = gw(tmp_path, mode="fresh")
    run(gf.chat(p, "s", "u"))
    assert p.calls == 2


def test_prompt_change_changes_key(tmp_path):
    g, _ = gw(tmp_path)
    p = Fake()
    run(g.chat(p, "s", "u1"))
    run(g.chat(p, "s", "u2"))
    run(g.chat(p, "s2", "u1"))
    assert p.calls == 3


def test_corrupt_cache_is_a_miss_and_is_rewritten(tmp_path):
    g, _ = gw(tmp_path)
    p = Fake()
    run(g.chat(p, "s", "u"))
    f = next((tmp_path / "c").rglob("*.json"))
    f.write_text("{not json")
    run(g.chat(p, "s", "u"))
    assert p.calls == 2
    run(g.chat(p, "s", "u"))
    assert p.calls == 2


def test_retry_on_429_then_success_uses_retry_after(tmp_path):
    g, sleeps = gw(tmp_path)
    p = Fake([ProviderError("rate", retriable=True, retry_after=7.0, status=429),
              ProviderError("5xx", retriable=True),
              {"text": "ok", "in_tok": 1, "out_tok": 1}])
    assert run(g.chat(p, "s", "u")) == "ok"
    assert sleeps[0] == 7.0 and sleeps[1] == 2.0  # base 1 * 2**1 * (0.5+0.5)


def test_permanent_error_not_retried_and_logged(tmp_path):
    g, sleeps = gw(tmp_path)
    p = Fake([ProviderError("bad request", retriable=False, status=400)])
    with pytest.raises(ProviderError):
        run(g.chat(p, "s", "u"))
    assert p.calls == 1 and sleeps == []
    row = g.ledger.db.execute("SELECT status, error FROM llm_calls").fetchone()
    assert row[0] == "error" and "bad request" in row[1]


def test_retries_are_bounded(tmp_path):
    g, _ = gw(tmp_path, max_retries=2)
    p = Fake([ProviderError("x", retriable=True)] * 5)
    with pytest.raises(ProviderError):
        run(g.chat(p, "s", "u"))
    assert p.calls == 3


def test_schema_repair_once_then_fail(tmp_path):
    g, _ = gw(tmp_path)
    bad = {"text": "{}", "in_tok": 1, "out_tok": 1}
    p = Fake([bad, {"text": json.dumps({"answer": "fixed"}), "in_tok": 1, "out_tok": 1}])
    assert run(g.generate(p, "s", "u", Out)).answer == "fixed"
    g2, _ = gw(tmp_path / "other")
    p2 = Fake([bad, bad])
    with pytest.raises(SchemaError):
        run(g2.generate(p2, "s", "u", Out))
    assert p2.calls == 2


def test_spend_cap_stops_before_next_call(tmp_path):
    # each call costs (100*1 + 10*2)/1e6 = 0.00012 dollars
    g, _ = gw(tmp_path, cap_usd=0.0002)
    p = Fake()
    run(g.chat(p, "s", "a"))
    run(g.chat(p, "s", "b"))  # spent 0.00012 < cap: allowed, reaches 0.00024
    with pytest.raises(BudgetExceeded):
        run(g.chat(p, "s", "c"))
    assert p.calls == 2
    run(g.chat(p, "s", "a"))  # cache hits are free and never blocked by the cap


def test_cap_without_price_is_config_error(tmp_path):
    g, _ = gw(tmp_path, cap_usd=1.0)
    with pytest.raises(ConfigError):
        run(g.chat(Fake(price=None), "s", "u"))


def test_resume_counts_prior_spend(tmp_path):
    led = Ledger(tmp_path / "l.sqlite")
    g1 = Gateway(cache_dir=tmp_path / "c", ledger=led, run_id="r", cap_usd=0.0001)
    run(g1.chat(Fake(), "s", "a"))
    g2 = Gateway(cache_dir=tmp_path / "c", ledger=Ledger(tmp_path / "l.sqlite"), run_id="r", cap_usd=0.0001)
    with pytest.raises(BudgetExceeded):
        run(g2.chat(Fake(), "s", "new"))


def test_ledger_totals_and_cached_flag(tmp_path):
    g, _ = gw(tmp_path)
    p = Fake()
    run(g.chat(p, "s", "u"))
    run(g.chat(p, "s", "u"))
    t = g.ledger.totals("r1")
    assert t["calls"] == 2 and t["in_tok"] == 200
    assert g.ledger.paid_usd("r1") == pytest.approx(0.00012)
    assert [r[0] for r in g.ledger.db.execute("SELECT cached FROM llm_calls ORDER BY ts")] == [0, 1]


def test_embed_batches_misses_and_caches_per_text(tmp_path):
    g, _ = gw(tmp_path)
    p = Fake()
    v = run(g.embed(p, ["a", "bb", "ccc"]))
    assert v == [[1.0, 1.0], [2.0, 1.0], [3.0, 1.0]]
    assert p.embeds == [["a", "bb"], ["ccc"]]
    v2 = run(g.embed(p, ["ccc", "dddd", "a"]))
    assert v2 == [[3.0, 1.0], [4.0, 1.0], [1.0, 1.0]]
    assert p.embeds[2:] == [["dddd"]]
    gr, _ = gw(tmp_path, mode="replay")
    with pytest.raises(CacheMiss):
        run(gr.embed(p, ["never seen"]))


def test_concurrency_limit_is_respected(tmp_path):
    live = {"now": 0, "max": 0}
    lock = threading.Lock()

    class Slow(Fake):
        def chat(self, *a):
            with lock:
                live["now"] += 1
                live["max"] = max(live["max"], live["now"])
            time.sleep(0.05)
            with lock:
                live["now"] -= 1
            return {"text": "t", "in_tok": 1, "out_tok": 1}

    g, _ = gw(tmp_path, concurrency=2)

    async def go():
        p = Slow()
        await asyncio.gather(*[g.chat(p, "s", f"u{i}") for i in range(8)])

    run(go())
    assert live["max"] <= 2


def test_identical_concurrent_calls_share_one_provider_call(tmp_path):
    n, lock = {"calls": 0}, threading.Lock()

    class Varying(Fake):
        def chat(self, *a):  # a nondeterministic model: every real call answers differently
            with lock:
                n["calls"] += 1
                k = n["calls"]
            time.sleep(0.05)
            return {"text": f"answer {k}", "in_tok": 1, "out_tok": 1}

    g, _ = gw(tmp_path, concurrency=4)

    async def go():
        p = Varying()
        return await asyncio.gather(*[g.chat(p, "s", "same prompt") for _ in range(3)], g.chat(p, "s", "other"))

    a, b, c, d = run(go())
    assert a == b == c and d != a and n["calls"] == 2
    g2, _ = gw(tmp_path, mode="replay")
    assert run(g2.chat(Fake(), "s", "same prompt")) == a  # replay gives every arm the answer it was scored on


def test_shared_call_failure_reaches_every_waiter(tmp_path):
    class Boom(Fake):
        def chat(self, *a):
            time.sleep(0.05)
            raise ProviderError("bad request", retriable=False)

    g, _ = gw(tmp_path)

    async def go():
        return await asyncio.gather(*[g.chat(Boom(), "s", "same") for _ in range(2)], return_exceptions=True)

    assert all(isinstance(r, ProviderError) for r in run(go()))


# -- providers: request building and error mapping against a fake transport ---------------------
def test_gemini_chat_and_embed_request_shape(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    seen = {}

    def post(url, headers, body, timeout=120):
        seen["url"], seen["headers"], seen["body"] = url, headers, body
        if url.endswith("generateContent"):
            return {"candidates": [{"content": {"parts": [{"text": "hi"}]}}],
                    "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2}}
        return {"embeddings": [{"values": [1, 2]}]}

    g = Gemini("gem-x", post=post)
    r = g.chat("sys", "usr", Out.model_json_schema(), 0.0)
    assert r == {"text": "hi", "in_tok": 3, "out_tok": 2}
    assert seen["headers"] == {"x-goog-api-key": "k"}
    assert seen["body"]["generationConfig"]["responseJsonSchema"]["title"] == "Out"
    assert seen["body"]["generationConfig"]["temperature"] == 0.0
    e = g.embed(["abcd" * 4])
    assert e == {"vectors": [[1, 2]], "in_tok": 4} and seen["url"].endswith("gem-x:batchEmbedContents")


def test_azure_request_shape_and_missing_env(monkeypatch):
    for k in ("PROVEIT_AZURE_ENDPOINT", "PROVEIT_AZURE_API_VERSION", "PROVEIT_AZURE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ConfigError, match="PROVEIT_AZURE_ENDPOINT"):
        AzureOpenAI("dep")
    monkeypatch.setenv("PROVEIT_AZURE_ENDPOINT", "https://x.example/")
    monkeypatch.setenv("PROVEIT_AZURE_API_VERSION", "2099-01-01")
    monkeypatch.setenv("PROVEIT_AZURE_API_KEY", "k")
    seen = {}

    def post(url, headers, body, timeout=120):
        seen.update(url=url, headers=headers, body=body)
        if "chat/completions" in url:
            return {"choices": [{"message": {"content": "yo"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}}
        return {"data": [{"index": 1, "embedding": [2]}, {"index": 0, "embedding": [1]}], "usage": {"prompt_tokens": 7}}

    a = AzureOpenAI("dep", post=post)
    assert a.chat("s", "u", None, None) == {"text": "yo", "in_tok": 5, "out_tok": 1}
    assert seen["url"] == "https://x.example/openai/deployments/dep/chat/completions?api-version=2099-01-01"
    assert "temperature" not in seen["body"] and seen["headers"] == {"api-key": "k"}
    assert a.embed(["a", "b"]) == {"vectors": [[1], [2]], "in_tok": 7}


def test_malformed_response_is_permanent_error(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    g = Gemini("m", post=lambda *a, **k: {"candidates": []})
    with pytest.raises(ProviderError) as e:
        g.chat("s", "u", None, None)
    assert not e.value.retriable


def test_make_provider_spec(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    p = make_provider("gemini:m", {"gemini:m": (0.1, 0.4)})
    assert p.price == Price(0.1, 0.4)
    with pytest.raises(ConfigError):
        make_provider("nocolon")
    with pytest.raises(ConfigError):
        make_provider("other:m")


def test_http_429_body_retry_delay_is_parsed(monkeypatch):
    import io
    import urllib.error

    from proveit.gateway import providers

    body = b'{"error": {"code": 429, "details": [{"retryDelay": "23s"}]}}'

    def boom(req, timeout=0):
        raise urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(body))

    monkeypatch.setattr(providers.urllib.request, "urlopen", boom)
    with pytest.raises(ProviderError) as e:
        providers.http_post_json("http://x", {}, {})
    assert e.value.retriable and e.value.retry_after == 23.0 and e.value.status == 429


def test_incomplete_read_is_a_retriable_transport_error(monkeypatch):
    import http.client
    import urllib.request

    from proveit.gateway.core import ProviderError
    from proveit.gateway.providers import http_post_json

    class Boom:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            raise http.client.IncompleteRead(b"abc", 10)

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Boom())
    try:
        http_post_json("http://x", {}, {})
    except ProviderError as e:
        assert e.retriable
    else:
        raise AssertionError("expected ProviderError")
