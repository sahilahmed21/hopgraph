"""Demo API (ARCHITECTURE 6.3): validation, side-by-side answer, per-side failure isolation, rate limit, budget cap,
examples are tune-only, health. Fakes only: no network, no HydraDB, no LLM."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from proveit.app import Service, create_app
from proveit.gateway import BudgetExceeded
from proveit.pack import Context, Passage


class FakeArm:
    def __init__(self, name, pids, fail=None):
        self.name, self.pids, self.fail = name, pids, fail

    async def retrieve(self, question, budget):
        if self.fail:
            raise self.fail
        ps = [Passage(p, f"text {p}", 1.0, "graph: seed p1 -e:x-> p2" if p == "p2" and self.name == "dsge" else "dense")
              for p in self.pids]
        return Context(passages=ps, tokens=10, latency_ms=5.0,
                       trace={"path": [{"seed_pid": "p1", "entity": "e:x", "pid": "p2"}] if self.name == "dsge" else []})


class FakeGateway:
    def __init__(self, exc=None):
        self.calls, self.exc = 0, exc

    async def chat_full(self, reader, system, user, temperature=0.0):
        self.calls += 1
        if self.exc:
            raise self.exc
        return {"text": "ANSWER", "in_tok": 10, "out_tok": 2, "ms": 7.0, "usd": 0.001}


CORPUS = {"p1": {"pid": "p1", "title": "T1", "text": "x"}, "p2": {"pid": "p2", "title": "T2", "text": "y"}}
EXAMPLES = [{"id": "q1", "question": "Who?", "answer": "A", "hops": 2}]


def client(rag=None, graph=None, gw=None, limit=10):
    svc = Service(rag or FakeArm("dense", ["p1"]), graph or FakeArm("dsge", ["p1", "p2"]), gw or FakeGateway(),
                  reader="r", corpus=CORPUS, examples=EXAMPLES, budget=1000)
    return TestClient(create_app(svc, rate_per_min=limit)), svc


def test_ask_returns_both_sides_with_path_and_sources():
    c, _ = client()
    r = c.post("/api/ask", json={"question": "Who wrote it?"})
    assert r.status_code == 200
    j = r.json()
    assert j["rag"]["answer"] == "ANSWER" and j["graph"]["answer"] == "ANSWER"
    assert [p["pid"] for p in j["graph"]["passages"]] == ["p1", "p2"]
    assert j["graph"]["passages"][1]["title"] == "T2"
    assert j["graph"]["path"] == [{"seed_pid": "p1", "entity": "e:x", "pid": "p2"}] and j["rag"]["path"] == []
    assert j["cost_usd"] == pytest.approx(0.002) and "retrieval_ms" in j["graph"]


@pytest.mark.parametrize("q", ["", "ab", "  a ", "x" * 301])
def test_question_length_validated(q):
    c, _ = client()
    assert c.post("/api/ask", json={"question": q}).status_code == 422


def test_graph_failure_does_not_hide_rag_answer():
    c, _ = client(graph=FakeArm("dsge", [], fail=RuntimeError("hydra down")))
    j = c.post("/api/ask", json={"question": "Who wrote it?"}).json()
    assert j["rag"]["answer"] == "ANSWER" and j["graph"] == {"error": "Graph answer unavailable."}


def test_sequential_questions_both_complete():
    c, svc = client()
    for question in ("Where is the first source?", "Where is the second source?"):
        response = c.post("/api/ask", json={"question": question})
        assert response.status_code == 200
        assert response.json()["question"] == question
        assert response.headers["X-Request-ID"]
    assert svc.gw.calls == 4


def test_timeout_retains_admission_until_work_settles():
    async def scenario():
        _, svc = client()
        release = asyncio.Event()
        done = asyncio.Event()
        calls = 0

        async def ask(question):
            nonlocal calls
            calls += 1
            if calls == 1:
                await release.wait()
                done.set()
            return {"rag": {}, "graph": {}, "question": question}

        svc.ask = ask
        app = create_app(svc, max_inflight=1, ask_timeout=.03)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            first = await c.post("/api/ask", json={"question": "first"})
            busy = await c.post("/api/ask", json={"question": "second"})
            assert (first.status_code, first.json()["code"]) == (504, "timeout")
            assert (busy.status_code, busy.json()["code"]) == (503, "busy")
            assert calls == 1
            release.set()
            await done.wait()
            await asyncio.sleep(0)
            assert (await c.post("/api/ask", json={"question": "second"})).status_code == 200
            assert calls == 2

    asyncio.run(scenario())


def test_readiness_checks_dependency_without_calling_reader():
    _, svc = client()
    available = True

    async def ready():
        return available

    with TestClient(create_app(svc, ready=ready)) as c:
        assert c.get("/readyz").json()["ready"] is True
        available = False
        assert c.get("/readyz").status_code == 503
        assert c.get("/healthz").status_code == 200
        assert svc.gw.calls == 0


def test_budget_exhausted_is_429():
    c, _ = client(gw=FakeGateway(exc=BudgetExceeded("cap")))
    assert c.post("/api/ask", json={"question": "Who wrote it?"}).status_code == 429


def test_rate_limit_per_ip():
    c, _ = client(limit=2)
    codes = [c.post("/api/ask", json={"question": "Who wrote it?"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_examples_and_health_and_page():
    c, _ = client()
    assert c.get("/api/examples").json() == EXAMPLES
    assert c.get("/healthz").json() == {"ok": True}
    assert c.get("/api/meta").json()["backend"] == "unknown"
    page = c.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "\"static/app.js\"" in page.text and "\"static/theme.css\"" in page.text
    assert "/api/ask" in c.get("/static/app.js").text
    assert c.get("/static/theme.css").status_code == 200
    # unfingerprinted site files must revalidate, or a browser pairs new HTML with a stale stylesheet
    assert c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/static/style.css").headers["cache-control"] == "no-cache"


def test_frontend_never_uses_innerhtml():
    from proveit.app import WEB

    for f in ("app.js", "index.html"):
        assert "innerHTML" not in (WEB / f).read_text(encoding="utf-8")  # dynamic text must go through textContent


def test_style_uses_theme_tokens_only():
    import re

    from proveit.app import WEB

    css = (WEB / "style.css").read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css), "literal colour in style.css: put it in theme.css"


def test_results_json_matches_bench_reports():
    import json
    import re

    from proveit.app import WEB

    root = WEB.parent.parent / "bench"
    reports = {"2wiki": (root / "report-w2-eval-1-replay.md").read_text(encoding="utf-8"),
               "musique": (root / "report-eval-final-2.md").read_text(encoding="utf-8")}
    data = json.loads((WEB / "results.json").read_text(encoding="utf-8"))["benchmarks"]
    for key, bench in data.items():
        row = {a["id"]: a for a in bench["arms"]}
        for line in reports[key].splitlines():
            m = re.match(r"\| (closed|bm25|dense|hybrid|dsge|dsge-dict) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \|", line)
            if m:
                a = row[m.group(1)]
                assert [f"{a[k]:.3f}" for k in ("em", "f1", "recall", "allgold")] == list(m.groups()[1:]), (key, m.group(1))
        assert len(row) == 6


# -- example questions for the demo ---------------------------------------------------------------
def test_pick_examples_prefers_requested_split_then_falls_back():
    from proveit.app import pick_examples

    qs = [{"id": f"q{i:02d}", "question": f"Q{i}?", "aliases": [f"a{i}"], "hops": 2, "split": "tune" if i < 3 else "eval"}
          for i in range(20)]
    ex = pick_examples(qs, "tune", 10)
    assert [e["id"] for e in ex] == ["q00", "q01", "q02"] and ex[0] == {"id": "q00", "question": "Q0?", "answer": "a0", "hops": 2}
    only_eval = [q for q in qs if q["split"] == "eval"]  # a benchmark with no tune split (2Wiki)
    ex = pick_examples(only_eval, "tune", 5)
    assert [e["id"] for e in ex] == ["q03", "q04", "q05", "q06", "q07"]
    assert pick_examples([], "tune", 5) == []


def test_outcome_examples_picks_first_by_id_and_counts(tmp_path):
    import sqlite3

    from proveit.app import outcome_examples

    db = str(tmp_path / "r.sqlite")
    c = sqlite3.connect(db)
    c.execute("create table answers (run_id, qid, arm, em, error)")
    rows = [("q1", 1.0, 0.0), ("q2", 0.0, 1.0), ("q3", 1.0, 0.0), ("q4", 1.0, 1.0), ("q5", 1.0, 0.0)]
    for qid, g, b in rows:
        c.executemany("insert into answers values ('r', ?, ?, ?, NULL)", [(qid, "dsge", g), (qid, "dense", b)])
    c.execute("insert into answers values ('r', 'q6', 'dsge', 1.0, 'boom')")  # errored question is excluded
    c.execute("insert into answers values ('r', 'q6', 'dense', 0.0, NULL)")
    c.commit()
    qs = [{"id": q, "question": f"Q{q}?", "aliases": ["a"], "hops": 2} for q, *_ in rows + [("q6",)]]
    ex = outcome_examples(db, "r", qs, n=2)
    assert [e["id"] for e in ex] == ["q1", "q3", "q2"]
    assert ex[0]["total"] == 3 and ex[0]["group"].startswith("graph right") and ex[2]["total"] == 1


def test_outcome_examples_missing_or_empty_db_falls_back(tmp_path):
    from proveit.app import outcome_examples

    assert outcome_examples(str(tmp_path / "nope.sqlite"), "r", []) == []
    import sqlite3
    sqlite3.connect(tmp_path / "empty.sqlite").close()
    assert outcome_examples(str(tmp_path / "empty.sqlite"), "r", []) == []


def test_live_prompt_answers_get_selfgraph_citation_check():
    from proveit.vqs_live import live_prompt

    class Gw(FakeGateway):
        def __init__(self, text):
            super().__init__()
            self.text = text

        async def chat_full(self, reader, system, user, temperature=0.0):
            return {"text": self.text, "in_tok": 1, "out_tok": 1, "ms": 1.0, "usd": 0.0}

    def ask(text):
        svc = Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1"]), Gw(text), reader="r", corpus=CORPUS,
                      examples=[], prompt=live_prompt)
        return asyncio.run(svc.ask("Q?"))["graph"]

    assert ask("It is text. [1]")["citations"]["ok"] is True
    assert ask("It is text.")["citations"]["uncited"] == 1
    assert "citations" not in ask("The passages do not contain the answer.")  # an honest abstention has nothing to cite
    assert "citations" not in asyncio.run(Service(FakeArm("dense", ["p1"]), FakeArm("dsge", ["p1"]), Gw("x"), reader="r",
                                                  corpus=CORPUS, examples=[]).ask("Q?"))["graph"]  # frozen benchmark prompt: no check


def test_index_html_ids_are_unique():
    # getElementById returns the first match, so a repeated id sends one script's output into another section
    import collections
    import re

    from proveit.app import WEB

    ids = re.findall(r'\bid="([^"]+)"', (WEB / "index.html").read_text(encoding="utf-8"))
    assert [i for i, n in collections.Counter(ids).items() if n > 1] == []
