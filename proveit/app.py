"""Demo API and page (ARCHITECTURE 6.3): one question, answered by dense RAG and by DSGE over the HydraDB graph,
side by side, with the passages, the graph path and the cost of each answer.

Read-only: no user text reaches Cypher (only the embedder and the reader see it), nothing is written to HydraDB.
The public endpoint spends the owner's model budget, so the gateway spend cap and a per-IP rate limit are on.
"""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from .gateway import BudgetExceeded
from .harness import build_prompt

MIN_Q, MAX_Q = 3, 300
WEB = Path(__file__).parent / "web"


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


class Service:
    def __init__(self, rag: Any, graph: Any, gateway: Any, *, reader: Any, corpus: dict[str, dict],
                 examples: list[dict], budget: int = 1000, backend: str = "unknown", chain: Any = None):
        self.rag, self.graph, self.gw, self.reader = rag, graph, gateway, reader
        self.corpus, self.examples, self.budget, self.backend = corpus, examples, budget, backend
        self.chain = chain  # ChainExplainer (HydraDB only): display-only evidence chain for the graph side

    async def _side(self, arm: Any, question: str) -> tuple[dict, float]:
        chain = None
        try:
            ctx = await arm.retrieve(question, self.budget)
            if self.chain is not None and arm is self.graph:  # runs alongside the reader call, never affects the answer
                chain = asyncio.create_task(self.chain.explain(list(ctx.pids), question))
            system, user = build_prompt(ctx, question)
            r = await self.gw.chat_full(self.reader, system, user, temperature=0.0)
        except BudgetExceeded:
            if chain:
                chain.cancel()
            raise
        except Exception as e:  # noqa: BLE001 - one side failing must not hide the other side's answer
            if chain:
                chain.cancel()
            return {"error": f"{type(e).__name__}: {e}"[:300]}, 0.0
        out = {
            "answer": r["text"].strip(),
            "passages": [{"pid": p.pid, "title": self.corpus.get(p.pid, {}).get("title", ""), "text": p.text,
                          "why": p.why} for p in ctx.passages],
            "path": ctx.trace.get("path", []),
            "retrieval_ms": round(ctx.latency_ms, 1), "reader_ms": round(r["ms"], 1),
        }
        if chain:
            out["chain"] = await chain
        return out, r["usd"]

    async def ask(self, question: str) -> dict:
        (rag, c1), (graph, c2) = await asyncio.gather(self._side(self.rag, question), self._side(self.graph, question))
        return {"question": question, "rag": rag, "graph": graph, "cost_usd": round(c1 + c2, 6)}


class RateLimit:
    def __init__(self, per_min: int):
        self.per_min, self.hits = per_min, defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_min:
            return False
        q.append(now)
        return True


def create_app(svc: Service, rate_per_min: int = 10, cors_origins: tuple[str, ...] = ()) -> FastAPI:
    app = FastAPI(title="Prove It demo", docs_url=None, redoc_url=None)
    if cors_origins:  # the static site (GitHub Pages) calls this server for live questions; only that origin may
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(CORSMiddleware, allow_origins=list(cors_origins), allow_methods=["GET", "POST"],
                           allow_headers=["content-type"])
    limiter = RateLimit(rate_per_min)

    @app.post("/api/ask")
    async def ask(body: Ask, request: Request):
        if not limiter.allow(request.client.host if request.client else "?"):
            raise HTTPException(429, f"rate limit: {rate_per_min} questions per minute")
        try:
            return await asyncio.wait_for(svc.ask(body.question), timeout=45)
        except BudgetExceeded:
            raise HTTPException(429, "demo budget used up; sample questions still work from cache")
        except asyncio.TimeoutError:
            raise HTTPException(504, "timed out")

    @app.get("/api/examples")
    async def examples():
        return svc.examples

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/api/meta")
    async def meta():
        return {"backend": svc.backend, "passages": len(svc.corpus), "chain": svc.chain is not None}

    @app.get("/")
    async def page():
        return FileResponse(WEB / "index.html")

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    return app
