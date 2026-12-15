"""Shared context types and the one packer every retriever arm uses (C3/C4 contract).

Token counting is deliberately simple and identical for all arms: ceil(chars / 4). It is a budget unit,
not the reader's billed tokens (those come from provider usage and are logged separately).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol


def count_tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


@dataclass
class Passage:
    pid: str
    text: str
    score: float = 0.0
    why: str = ""


@dataclass
class Context:
    passages: list[Passage] = field(default_factory=list)
    tokens: int = 0
    latency_ms: float = 0.0
    extra_usd: float = 0.0  # model spend inside retrieval (e.g. a query-rewrite call); the harness adds it to the reader cost
    trace: dict = field(default_factory=dict)

    @property
    def pids(self) -> list[str]:
        return [p.pid for p in self.passages]


def pack(ordered: list[Passage], budget_tokens: int) -> Context:
    """First-fit in rank order: add each passage that still fits, skip one that does not and keep going,
    drop repeated pids (the first, i.e. best-ranked, occurrence wins). Never truncates a passage."""
    out, used, seen = [], 0, set()
    for p in ordered:
        if p.pid in seen:
            continue
        t = count_tokens(p.text)
        if used + t <= budget_tokens:
            out.append(p)
            used += t
            seen.add(p.pid)
    return Context(passages=out, tokens=used)


class Retriever(Protocol):
    name: str

    async def retrieve(self, question: str, budget_tokens: int) -> Context: ...
