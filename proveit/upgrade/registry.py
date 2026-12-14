"""npm registry facts: per-version peerDependencies, engines, dependencies, bin. Reads abbreviated packuments only."""
from __future__ import annotations

import json

from .http import Http, Permanent, Refused

ABBREV = "application/vnd.npm.install-v1+json"


def packument(http: Http, name: str) -> dict:
    """{version: {peer, engines, deps, bin}} for one package; {} if the registry has no such package."""
    url = "https://registry.npmjs.org/" + name.replace("/", "%2F")
    try:
        d = json.loads(http.get_bytes(url, accept=ABBREV, max_bytes=60_000_000))
    except (Permanent, Refused):
        return {}  # unknown package or too large to read; the rule sees no peers for it
    out = {}
    for v, m in (d.get("versions") or {}).items():
        out[v] = {"peer": m.get("peerDependencies") or {}, "engines": m.get("engines") or {},
                  "deps": m.get("dependencies") or {}, "bin": bool(m.get("bin"))}
    return out
