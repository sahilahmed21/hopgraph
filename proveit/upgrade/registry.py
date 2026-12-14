"""npm registry facts: per-version peerDependencies, engines, dependencies, bin. Reads abbreviated packuments only."""
from __future__ import annotations

import json

from .http import Http, Permanent, Refused

def _obj(x) -> dict:
    """Registry metadata is user-authored: a field that should be an object can be a string or list."""
    return x if isinstance(x, dict) else {}


ABBREV = "application/vnd.npm.install-v1+json"


def packument(http: Http, name: str) -> dict:
    """{version: {peer, engines, deps, bin}} for one package; {} if the registry has no such package."""
    url = "https://registry.npmjs.org/" + name.replace("/", "%2F")
    try:
        d = json.loads(http.get_bytes(url, accept=ABBREV, max_bytes=15_000_000))
    except (Permanent, Refused):
        return {}  # unknown package or too large to read; the rule sees no peers for it
    out = {}
    for v, m in (d.get("versions") or {}).items():
        opt = {k for k, x in (_obj(m.get("peerDependenciesMeta"))).items() if isinstance(x, dict) and x.get("optional")}
        out[v] = {"peer": {k: r for k, r in _obj(m.get("peerDependencies")).items() if k not in opt}, "peer_optional": sorted(opt), "engines": _obj(m.get("engines")),
                  "deps": _obj(m.get("dependencies")), "bin": bool(m.get("bin"))}
    return out
