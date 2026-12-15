"""Demo API and page (ARCHITECTURE 6.3): one question, answered by dense RAG and by DSGE over the HydraDB graph,
side by side, with the passages, the graph path and the cost of each answer.

Read-only: no user text reaches Cypher (only the embedder and the reader see it), nothing is written to HydraDB.
The public endpoint spends the owner's model budget, so the gateway spend cap and a per-IP rate limit are on.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import re
import time
from collections import defaultdict, deque
from contextlib import suppress
from pathlib import Path
from typing import Any, Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from selfgraph.citations import check_citations

from .gateway import BudgetExceeded
from . import versiondiff
from . import support
from .harness import build_prompt
from .versiondiff import MAX_BYTES

MIN_Q, MAX_Q = 3, 300
WEB = Path(__file__).parent / "web"
log = logging.getLogger("uvicorn.error").getChild("hopgraph")


def pick_examples(questions: list[dict], split: str, n: int = 10) -> list[dict]:
    """Sample questions for the demo page: the requested split if it has any (MuSiQue tune), else the first n of the
    whole set (2Wiki has no tune split). Demo only: nothing is tuned on them."""
    pool = [q for q in questions if q.get("split") == split] or list(questions)
    return [{"id": q["id"], "question": q["question"], "answer": q["aliases"][0], "hops": q["hops"]}
            for q in sorted(pool, key=lambda q: q["id"])[:n]]


def outcome_examples(db: str, run_id: str, questions: list[dict], n: int = 4, graph: str = "dsge", base: str = "dense") -> list[dict]:
    """Real eval outcomes for the demo, no hand-picking: the first n question ids (sorted) where the graph arm got an
    exact match and the baseline did not, and the first n where it was the other way round. `total` is the full count."""
    import sqlite3

    if not Path(db).exists():  # results are not in git: a fresh checkout falls back to plain sample questions
        return []
    try:
        rows = sqlite3.connect(db).execute("select qid, arm, em, error from answers where run_id=? and arm in (?,?)", (run_id, graph, base)).fetchall()
    except sqlite3.Error:
        return []
    by: dict[str, dict] = {}
    for qid, arm, em, err in rows:
        by.setdefault(qid, {})[arm] = None if err else em
    qs = {q["id"]: q for q in questions}
    out = []
    for group, want in (("graph right, vector wrong", (1.0, 0.0)), ("vector right, graph wrong", (0.0, 1.0))):
        hits = sorted(q for q, v in by.items() if q in qs and v.get(graph) is not None and v.get(base) is not None and (v[graph], v[base]) == want)
        out += [{"id": q, "question": qs[q]["question"], "answer": qs[q]["aliases"][0], "hops": qs[q]["hops"], "group": group, "total": len(hits)} for q in hits[:n]]
    return out


class Ask(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def _len(cls, v: str) -> str:
        v = v.strip()
        if not MIN_Q <= len(v) <= MAX_Q:
            raise ValueError(f"question must be {MIN_Q} to {MAX_Q} characters")
        return v


class Diff(BaseModel):
    old: str
    new: str

    @field_validator("old", "new")
    @classmethod
    def _present(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("document is empty")
        return v


class Screen(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _len(cls, v: str) -> str:
        v = v.strip()
        if not 2 <= len(v) <= 100:
            raise ValueError("name must be 2 to 100 characters")
        return v


_ABSTAINS = re.compile(r"\bpassages?\b.{0,40}\b(do|does|did) not\b", re.I)  # an honest "not in the passages" has nothing to cite


class Service:
    def __init__(self, rag: Any, graph: Any, gateway: Any, *, reader: Any, corpus: dict[str, dict],
                 examples: list[dict], budget: int = 1000, backend: str = "unknown", chain: Any = None, screener: Any = None,
                 screen_examples: list[str] | None = None, guard: Any = None, prompt: Any = None):
        self.cite = prompt is not None
        self.prompt = prompt or build_prompt  # (ctx, question) -> (system, user); the live service asks for [n] citations
        self.guard = guard  # question -> refusal side dict for the graph side (no model call), or None
        self.rag, self.graph, self.gw, self.reader = rag, graph, gateway, reader
        self.corpus, self.examples, self.budget, self.backend = corpus, examples, budget, backend
        self.chain = chain  # ChainExplainer (HydraDB only): display-only evidence chain for the graph side
        self.screener, self.screen_examples = screener, screen_examples or []  # Screener (HydraDB only): relatives screening

    async def retrieve(self, question: str) -> dict:
        """Graph retrieval only, for teams that bring their own reader: passages with the reason each was picked, and the
        evidence chain. No reader call; the only model call is the query embedding."""
        ctx = await self.graph.retrieve(question, self.budget)
        chain = asyncio.create_task(self.chain.explain(list(ctx.pids), question)) if self.chain is not None else None
        out = {"question": question, "budget_tokens": self.budget, "retrieval_ms": round(ctx.latency_ms, 1),
               "passages": [{"pid": p.pid, "title": self.corpus.get(p.pid, {}).get("title", ""), "text": p.text, "why": p.why}
                            for p in ctx.passages], "path": ctx.trace.get("path", [])}
        if chain:
            out["chain"] = await chain
        return out

    async def screen(self, name: str) -> dict:
        found = self.screener.find(name)
        if not found:
            return {"found": False, "name": name, "suggestions": self.screener.suggest(name)}
        return {"found": True, "ambiguous": [{"sid": s, "name": self.screener.people[s]} for s in found[1:]],
                **await self.screener.screen(found[0])}

    async def _side(self, arm: Any, question: str) -> tuple[dict, float]:
        chain = None
        try:
            ctx = await arm.retrieve(question, self.budget)
            if self.chain is not None and arm is self.graph:  # runs alongside the reader call, never affects the answer
                chain = asyncio.create_task(self.chain.explain(list(ctx.pids), question))
            system, user = self.prompt(ctx, question)
            r = await self.gw.chat_full(self.reader, system, user, temperature=0.0)
        except BudgetExceeded:
            if chain:
                chain.cancel()
                with suppress(asyncio.CancelledError):
                    await chain
            raise
        except Exception as e:  # noqa: BLE001 - one side failing must not hide the other side's answer
            if chain:
                chain.cancel()
                with suppress(asyncio.CancelledError):
                    await chain
            name = "Graph" if arm is self.graph else "Vector"
            log.warning("demo_arm_error arm=%s error_type=%s", name.lower(), type(e).__name__)
            return {"error": f"{name} answer unavailable."}, 0.0
        out = {
            "answer": r["text"].strip(),
            "passages": [{"pid": p.pid, "title": self.corpus.get(p.pid, {}).get("title", ""), "text": p.text,
                          "why": p.why} for p in ctx.passages],
            "path": ctx.trace.get("path", []),
            "retrieval_ms": round(ctx.latency_ms, 1), "reader_ms": round(r["ms"], 1),
        }
        if "projects" in ctx.trace:  # version-scoped retrieval: say what it was scoped to and what it read
            out["scope"] = {**ctx.trace, "change_records": sum(1 for p in ctx.passages if p.pid.startswith("chg")),
                            "document_passages": sum(1 for p in ctx.passages if not p.pid.startswith(("chg", "registry")))}
        checked = support.check(out["answer"], [p.text for p in ctx.passages])
        if checked:
            out["support"] = checked
        if self.cite and ctx.passages and not _ABSTAINS.search(out["answer"]):  # SelfGraph's own citation check (no model): [n] markers against the numbered passages
            rep = check_citations(out["answer"], [{"n": i, "text": p.text} for i, p in enumerate(ctx.passages, 1)])
            out["citations"] = {"ok": rep.ok, "unknown": rep.unknown, "uncited": len(rep.uncited),
                                "unsupported": [{"sentence": u.sentence, "missing": u.missing} for u in rep.unsupported]}
        if chain:
            out["chain"] = await chain
        return out, r["usd"]

    async def ask(self, question: str) -> dict:
        refused = self.guard(question) if self.guard else None
        if inspect.isawaitable(refused):
            refused = await refused

        async def graph_side():
            return (refused, 0.0) if refused else await self._side(self.graph, question)

        sides = await asyncio.gather(self._side(self.rag, question), graph_side(), return_exceptions=True)
        for side in sides:
            if isinstance(side, BaseException):
                raise side
        (rag, c1), (graph, c2) = sides
        return {"question": question, "rag": rag, "graph": graph, "cost_usd": round(c1 + c2, 6)}


class RateLimit:
    def __init__(self, per_min: int, max_clients: int = 4096):
        self.per_min, self.hits = per_min, defaultdict(deque)
        self.max_clients, self.next_cleanup = max_clients, 0.0

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if now >= self.next_cleanup:
            for client, hits in list(self.hits.items()):
                if not hits or now - hits[-1] >= 60:
                    del self.hits[client]
            self.next_cleanup = now + 60
        if key not in self.hits and len(self.hits) >= self.max_clients:
            return False
        q = self.hits[key]
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= self.per_min:
            return False
        q.append(now)
        return True


def create_app(svc: Service, rate_per_min: int = 10, cors_origins: tuple[str, ...] = (), *,
               ready: Callable[[], Awaitable[bool]] | None = None, max_inflight: int = 2, max_diffs: int = 2,
               ask_timeout: float = 45, retrieve_timeout: float = 30) -> FastAPI:
    app = FastAPI(title="Prove It demo", docs_url=None, redoc_url=None)
    if cors_origins:  # the static site (GitHub Pages) calls this server for live questions; only that origin may
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(CORSMiddleware, allow_origins=list(cors_origins), allow_methods=["GET", "POST"],
                           allow_headers=["content-type"], expose_headers=["Retry-After", "X-Request-ID"])
    @app.middleware("http")
    async def small_diff_bodies(request: Request, call_next):
        if request.url.path == "/api/diff" and int(request.headers.get("content-length") or 0) > 4 * MAX_BYTES:
            return JSONResponse({"detail": "request body too large"}, status_code=413)
        return await call_next(request)

    @app.middleware("http")
    async def revalidate_site_files(request: Request, call_next):
        # The page and its CSS/JS are not fingerprinted here, so a browser must revalidate (cheap 304 by ETag) instead of
        # pairing new HTML with a stale cached stylesheet.
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    limiter = RateLimit(rate_per_min)
    screen_rate = rate_per_min * 4  # reads HydraDB only, no model call: cheaper than a question
    screen_limiter = RateLimit(screen_rate)
    diffs_running = 0
    diff_limiter = RateLimit(rate_per_min * 4)  # no model call and no HydraDB: only CPU on a bounded input
    active: set[asyncio.Task] = set()

    async def model_request(operation, handler, question, request, timeout):
        request_id = uuid4().hex
        headers = {"X-Request-ID": request_id, "Cache-Control": "no-store"}

        def fail(status, code, detail, retry_after=None):
            if retry_after:
                headers["Retry-After"] = retry_after
            log.info("demo_request id=%s operation=%s status=%d reason=%s", request_id, operation, status, code)
            return JSONResponse({"code": code, "detail": detail}, status_code=status, headers=headers)

        if not limiter.allow(request.client.host if request.client else "?"):
            return fail(429, "rate_limit", "Question rate limit reached.", "60")
        if len(active) >= max_inflight:
            return fail(503, "busy", "The live service is busy.", "5")
        start = time.monotonic()
        task = asyncio.create_task(handler(question))
        active.add(task)

        def finished(done):
            active.discard(done)
            error = done.exception() if not done.cancelled() else None
            outcome = type(error).__name__ if error else "cancelled" if done.cancelled() else "complete"
            log.info("demo_request_finished id=%s operation=%s outcome=%s duration_ms=%d",
                     request_id, operation, outcome, (time.monotonic() - start) * 1000)

        task.add_done_callback(finished)
        try:
            result = await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        except BudgetExceeded:
            return fail(429, "budget_exhausted", "The live demo budget has been reached.")
        except asyncio.TimeoutError:
            return fail(504, "timeout", "The live request timed out. It may still be finishing.")
        except Exception:
            return fail(503, "dependency_unavailable", "Live retrieval is unavailable.")
        if operation == "ask" and all("error" in result[arm] for arm in ("rag", "graph")):
            return fail(503, "dependency_unavailable", "Both live answers are unavailable.")
        return JSONResponse(result, headers=headers)

    @app.post("/api/ask")
    async def ask(body: Ask, request: Request):
        return await model_request("ask", svc.ask, body.question, request, ask_timeout)

    @app.post("/api/retrieve")
    async def retrieve(body: Ask, request: Request):
        return await model_request("retrieve", svc.retrieve, body.question, request, retrieve_timeout)

    @app.post("/api/screen")
    async def screen(body: Screen, request: Request):
        if svc.screener is None:
            raise HTTPException(404, "screening needs the HydraDB backend")
        if not screen_limiter.allow(request.client.host if request.client else "?"):
            raise HTTPException(429, f"rate limit: {screen_rate} screens per minute")
        return await svc.screen(body.name)

    @app.post("/api/diff")
    async def diff(body: Diff, request: Request):
        if not diff_limiter.allow(request.client.host if request.client else "?"):
            raise HTTPException(429, "rate limit: too many comparisons")
        if max(len(body.old.encode()), len(body.new.encode())) > MAX_BYTES:
            raise HTTPException(413, f"each document must be at most {MAX_BYTES} bytes")
        # sections() is plain CPU work, so it runs off the event loop inside compare's caller below
        nonlocal diffs_running
        if diffs_running >= max_diffs:
            raise HTTPException(503, "busy: try again in a few seconds", headers={"Retry-After": "5"})
        diffs_running += 1
        try:
            return await versiondiff.compare(body.old, body.new)
        except ValueError as e:
            raise HTTPException(422, str(e))
        finally:
            diffs_running -= 1

    @app.get("/api/screen/suggest")
    async def suggest(q: str = ""):
        return svc.screener.suggest(q[:100]) if svc.screener is not None else []

    @app.get("/api/examples")
    async def examples():
        return svc.examples

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/readyz")
    async def readyz():
        try:
            available = ready is not None and await asyncio.wait_for(ready(), timeout=2)
        except Exception as error:
            log.warning("demo_readiness_error error_type=%s", type(error).__name__)
            available = False
        return JSONResponse({"ready": bool(available), "backend": svc.backend},
                            status_code=200 if available else 503, headers={"Cache-Control": "no-store"})

    @app.get("/api/meta")
    async def meta():
        return {"backend": svc.backend, "passages": len(svc.corpus), "chain": svc.chain is not None,
                "screen": svc.screener is not None, "screen_examples": svc.screen_examples,
                "scope_store": getattr(svc, "scope_store", None)}

    @app.get("/")
    async def page():
        return FileResponse(WEB / "index.html")

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    return app
