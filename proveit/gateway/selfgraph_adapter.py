"""Adapters so SelfGraph can use the gateway.

SelfGraph protocols (verified in selfgraph/protocols.py and llm/base.py):
  LLMClient.generate(*, system, user, output) -> output instance
  Embedder.embed(texts) -> list of vectors, one per text, all one length
"""
from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel

from .core import Gateway, Provider

T = TypeVar("T", bound=BaseModel)


class SelfGraphLLM:
    def __init__(self, gateway: Gateway, provider: Provider):
        self._g, self._p = gateway, provider

    async def generate(self, *, system: str, user: str, output: type[T]) -> T:
        return await self._g.generate(self._p, system, user, output)


class SelfGraphEmbedder:
    def __init__(self, gateway: Gateway, provider: Provider):
        self._g, self._p = gateway, provider

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._g.embed(self._p, texts)
