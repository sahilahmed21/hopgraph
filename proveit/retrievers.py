"""C3 baseline retrievers. All rank the WHOLE corpus (cross-question distractors included) and hand an
ordered list to the shared packer. No arm packs its own context and none falls back silently to another."""
from __future__ import annotations

import re
import time

import numpy as np
from rank_bm25 import BM25Okapi

from .gateway import Gateway
from .pack import Context, Passage, pack

_TOK = re.compile(r"\w+")
RRF_K = 60


def tokenize(s: str) -> list[str]:
    return _TOK.findall(s.lower())


def passage_text(c: dict) -> str:
    return f"{c['title']}. {c['text']}"


class ClosedBook:
    name = "closed"

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        return Context()


class Bm25:
    name = "bm25"

    def __init__(self, corpus: list[dict]):
        self.docs = corpus
        self.bm25 = BM25Okapi([tokenize(passage_text(c)) for c in corpus])

    def ranked(self, question: str, depth: int | None = None) -> list[tuple[int, float]]:
        scores = self.bm25.get_scores(tokenize(question))
        idx = np.argsort(-scores, kind="stable")[:depth]
        return [(int(i), float(scores[i])) for i in idx]

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        ctx = pack([Passage(self.docs[i]["pid"], passage_text(self.docs[i]), s, "bm25")
                    for i, s in self.ranked(question)], budget_tokens)
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx


class Dense:
    name = "dense"

    def __init__(self, corpus: list[dict], vectors: np.ndarray, gateway: Gateway, embedder):
        self.docs, self.gw, self.emb = corpus, gateway, embedder
        norm = np.linalg.norm(vectors, axis=1, keepdims=True)
        self.m = vectors / np.where(norm == 0, 1, norm)

    @classmethod
    async def build(cls, corpus: list[dict], gateway: Gateway, embedder) -> "Dense":
        vecs = await gateway.embed(embedder, [passage_text(c) for c in corpus])
        return cls(corpus, np.asarray(vecs, dtype=np.float32), gateway, embedder)

    async def prepare(self, questions: list[dict]) -> None:
        """Embed (and cache) every question once, before timing starts."""
        await self.gw.embed(self.emb, [q["question"] for q in questions])

    async def ranked(self, question: str, depth: int | None = None) -> list[tuple[int, float]]:
        q = np.asarray((await self.gw.embed(self.emb, [question]))[0], dtype=np.float32)
        q = q / (np.linalg.norm(q) or 1.0)
        sims = self.m @ q
        idx = np.argsort(-sims, kind="stable")[:depth]
        return [(int(i), float(sims[i])) for i in idx]

    async def passages(self, question: str) -> list[Passage]:
        """Full dense ranking as Passages; used as the `fill` for graph+dense."""
        return [Passage(self.docs[i]["pid"], passage_text(self.docs[i]), s, "dense")
                for i, s in await self.ranked(question)]

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        ctx = pack(await self.passages(question), budget_tokens)
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx


class Dense2Hop:
    """The vector index's own answer to multi-hop questions: dense retrieval, one LLM-written follow-up query
    built from the top passages, then reciprocal rank fusion (k=60, depth 100, as in Hybrid) of the two rankings.
    Every parameter is fixed in bench/prereg-baseline2.md and was not tuned on any question. The extra model
    call is billed to this arm (`extra_usd`) and its time is part of `latency_ms`."""
    name = "dense-2hop"
    SYSTEM = ("You answer multi-hop questions by searching a passage collection in two steps. You see the question "
              "and the passages the first search returned. Write ONE new search query that would find the passage "
              "still missing, usually the one about an entity that the passages mention but do not describe. "
              "Reply with the query only, on one line.")

    def __init__(self, dense: Dense, gateway: Gateway, reader, seeds: int = 5, depth: int = 100):
        self.dense, self.gw, self.reader, self.seeds, self.depth = dense, gateway, reader, seeds, depth

    async def prepare(self, questions: list[dict]) -> None:
        await self.dense.prepare(questions)

    async def follow_up(self, question: str, first: list[Passage]) -> tuple[str, float]:
        """The follow-up search query (empty if the reader returned nothing) and what it cost."""
        shown = "\n\n".join(f"[{i}] {p.text}" for i, p in enumerate(first[: self.seeds], 1))
        r = await self.gw.chat_full(self.reader, self.SYSTEM,
                                    f"Question: {question}\n\nPassages:\n{shown}\n\nSearch query:", temperature=0.0)
        lines = r["text"].strip().splitlines()
        return (lines[0].strip().strip('"') if lines else ""), r["usd"]

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        first = await self.dense.passages(question)
        follow, usd = await self.follow_up(question, first)
        second = await self.dense.passages(follow) if follow else []
        fused: dict[str, float] = {}
        by_pid: dict[str, Passage] = {}
        for ranking in (first[: self.depth], second[: self.depth]):
            for rank, p in enumerate(ranking):
                fused[p.pid] = fused.get(p.pid, 0.0) + 1.0 / (RRF_K + rank + 1)
                by_pid.setdefault(p.pid, p)
        order = sorted(fused, key=lambda k: (-fused[k], k))
        ctx = pack([Passage(k, by_pid[k].text, fused[k], "dense-2hop") for k in order], budget_tokens)
        ctx.extra_usd = usd
        ctx.trace = {"follow_up": follow, "empty_follow_up": not follow}
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx


class Hybrid:
    """Reciprocal rank fusion (k=60) of BM25 and dense over the top `depth` of each. The bar to beat."""
    name = "hybrid"

    def __init__(self, bm25: Bm25, dense: Dense, depth: int = 100):
        self.bm25, self.dense, self.depth, self.docs = bm25, dense, depth, bm25.docs

    async def prepare(self, questions: list[dict]) -> None:
        await self.dense.prepare(questions)

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        fused: dict[int, float] = {}
        for ranking in (self.bm25.ranked(question, self.depth), await self.dense.ranked(question, self.depth)):
            for rank, (i, _) in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)
        order = sorted(fused, key=lambda i: (-fused[i], i))
        ctx = pack([Passage(self.docs[i]["pid"], passage_text(self.docs[i]), fused[i], "rrf") for i in order],
                   budget_tokens)
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        return ctx
