"""Allow-listed, size-capped, cached HTTP reads for GitHub and the npm registry. Reads only: no write ever leaves this module.

A failure is classified, not swallowed: Transient (retry with backoff, bounded), Permanent (404 and other 4xx) and
Refused (host not allowed, body too large). Responses are cached by URL hash so a snapshot is reproducible and repeating
a case makes no new request."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_HOSTS = frozenset({"api.github.com", "raw.githubusercontent.com", "registry.npmjs.org", "codeload.github.com"})
MAX_BYTES = 8_000_000
RETRIES = 3


class Refused(Exception):
    """The request is not allowed (host, scheme or size). Never retried."""


class Permanent(Exception):
    """The server answered with a client error that retrying will not change (404, 403 without rate limit, 410)."""

    def __init__(self, status: int, url: str):
        super().__init__(f"{status} {url}")
        self.status = status


class Transient(Exception):
    """Rate limit, timeout or server error after the bounded retries."""


def github_token() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


class Http:
    def __init__(self, cache_dir: str | Path | None = None, *, opener=urllib.request.urlopen, token: str | None = None,
                 sleep=time.sleep, timeout: float = 20.0):
        self.cache = Path(cache_dir) if cache_dir else None
        self.opener, self.token, self.sleep, self.timeout = opener, token if token is not None else github_token(), sleep, timeout
        self.requests = 0  # real network requests made, for tests and for rate accounting
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)

    def _check(self, url: str) -> None:
        u = urlparse(url)
        if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
            raise Refused(f"host not allowed: {u.hostname}")

    def get_bytes(self, url: str, *, accept: str = "application/vnd.github+json", max_bytes: int = MAX_BYTES,
                  cache: bool = True) -> bytes:
        self._check(url)
        key = self.cache / hashlib.sha256(f"{accept}\n{url}".encode()).hexdigest() if self.cache and cache else None
        if key and key.exists():
            return key.read_bytes()
        headers = {"Accept": accept, "User-Agent": "hopgraph-upgrade"}
        if self.token and urlparse(url).hostname in ("api.github.com", "codeload.github.com"):
            headers["Authorization"] = f"Bearer {self.token}"
        last: Exception | None = None
        for attempt in range(RETRIES):
            try:
                self.requests += 1
                with self.opener(urllib.request.Request(url, headers=headers), timeout=self.timeout) as r:
                    body = r.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise Refused(f"body over {max_bytes} bytes: {url}")
                if key:
                    key.write_bytes(body)
                return body
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) or (e.code == 403 and e.headers.get("x-ratelimit-remaining") == "0"):
                    last = e
                    self.sleep(min(2 ** attempt, 8))
                    continue
                raise Permanent(e.code, url) from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last = e
                self.sleep(min(2 ** attempt, 8))
        raise Transient(f"{type(last).__name__}: {url}")

    def get_json(self, url: str, accept: str = "application/vnd.github+json"):
        return json.loads(self.get_bytes(url, accept=accept))
