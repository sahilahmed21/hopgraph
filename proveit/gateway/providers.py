"""REST providers (Gemini, Azure OpenAI) over urllib. No litellm: it is blocked by Windows Application Control.

Request shapes follow the vendors' public REST docs and are covered by unit tests with a fake transport.
They have NOT been exercised against the live APIs yet. Keys come from the environment only and never
appear in errors or logs.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from functools import partial

from .core import ConfigError, Price, ProviderError


def http_post_json(url: str, headers: dict, body: dict, timeout: float = 120) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        snippet = e.read().decode("utf-8", "replace")[:1200]
        ra = e.headers.get("Retry-After") if e.headers else None
        try:
            retry_after = float(ra) if ra else None
        except ValueError:
            retry_after = None
        if retry_after is None:  # Gemini reports the wait in the body: "retryDelay": "23s"
            m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', snippet)
            retry_after = float(m.group(1)) if m else None
        raise ProviderError(f"HTTP {e.code}: {snippet}", status=e.code, retry_after=retry_after,
                            retriable=e.code in (408, 429) or e.code >= 500) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError, http.client.HTTPException) as e:
        raise ProviderError(f"transport error: {type(e).__name__}", retriable=True) from None


def _env(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise ConfigError(f"missing environment variable {name}")
    return v


class Gemini:
    name = "gemini"
    embed_batch = 64

    def __init__(self, model: str, price: Price | None = None, *, post=http_post_json):
        self.model, self.price, self._post = model, price, post
        self._key = _env("GEMINI_API_KEY")

    def _url(self, method: str) -> str:
        return f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:{method}"

    def chat(self, system, user, schema, temperature):
        cfg: dict = {}
        if schema is not None:
            cfg |= {"responseMimeType": "application/json", "responseJsonSchema": schema}
        if temperature is not None:
            cfg["temperature"] = temperature
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}], "generationConfig": cfg}
        d = self._post(self._url("generateContent"), {"x-goog-api-key": self._key}, body)
        try:
            text = d["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("no candidate text in response", retriable=False) from None
        u = d.get("usageMetadata", {})
        return {"text": text, "in_tok": u.get("promptTokenCount", 0), "out_tok": u.get("candidatesTokenCount", 0)}

    def embed(self, texts):
        body = {"requests": [{"model": f"models/{self.model}", "content": {"parts": [{"text": t}]}} for t in texts]}
        d = self._post(self._url("batchEmbedContents"), {"x-goog-api-key": self._key}, body)
        try:
            vecs = [e["values"] for e in d["embeddings"]]
        except (KeyError, TypeError):
            raise ProviderError("no embeddings in response", retriable=False) from None
        # the API reports no token usage for embeddings: estimate at 4 characters per token
        return {"vectors": vecs, "in_tok": sum(len(t) for t in texts) // 4}


class AzureOpenAI:
    name = "azure"
    embed_batch = 64

    def __init__(self, deployment: str, price: Price | None = None, *, post=http_post_json):
        self.model, self.price, self._post = deployment, price, post
        self._endpoint = _env("PROVEIT_AZURE_ENDPOINT").rstrip("/")
        self._version = _env("PROVEIT_AZURE_API_VERSION")
        self._key = _env("PROVEIT_AZURE_API_KEY")

    def _url(self, path: str) -> str:
        return (f"{self._endpoint}/openai/deployments/{urllib.parse.quote(self.model)}/{path}"
                f"?api-version={urllib.parse.quote(self._version)}")

    def chat(self, system, user, schema, temperature):
        body: dict = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if schema is not None:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "output", "schema": schema, "strict": False}}
        if temperature is not None:  # some deployments reject non-default values; omit unless set
            body["temperature"] = temperature
        d = self._post(self._url("chat/completions"), {"api-key": self._key}, body)
        try:
            text = d["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("no message content in response", retriable=False) from None
        u = d.get("usage", {})
        return {"text": text, "in_tok": u.get("prompt_tokens", 0), "out_tok": u.get("completion_tokens", 0)}

    def embed(self, texts):
        d = self._post(self._url("embeddings"), {"api-key": self._key}, {"input": texts})
        try:
            vecs = [x["embedding"] for x in sorted(d["data"], key=lambda x: x["index"])]
        except (KeyError, TypeError):
            raise ProviderError("no embeddings in response", retriable=False) from None
        return {"vectors": vecs, "in_tok": d.get("usage", {}).get("prompt_tokens", 0)}


def make_provider(spec: str, prices: dict[str, tuple[float, float]] | None = None, *, timeout: float = 120):
    """spec is 'gemini:<model>' or 'azure:<deployment>'. prices maps spec -> ($/M in, $/M out)."""
    family, _, model = spec.partition(":")
    if not model:
        raise ConfigError(f"provider spec must look like 'gemini:<model>', got {spec!r}")
    p = Price(*prices[spec]) if prices and spec in prices else None
    post = partial(http_post_json, timeout=timeout)
    if family == "gemini":
        return Gemini(model, p, post=post)
    if family == "azure":
        return AzureOpenAI(model, p, post=post)
    raise ConfigError(f"unknown provider family {family!r}")
