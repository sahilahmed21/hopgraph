"""Support check for a live answer: do the specific terms it states appear in the passages the reader was given?

Deterministic, no model. A "term" is a version number (`10.3.1`, `v8.0.0`), a backticked span, or an identifier that
looks like code (`tls.createServer`, `SSL_OP_NO_TLSv1`, `ecdhCurve`). A term that is absent from every passage is
flagged; a term that is present is only shown to be in the context, not to support the claim. This is not SelfGraph's
`check_citations` and does not read meaning: it catches an answer that invents a version number or a function name.
"""
from __future__ import annotations

import re

_VERSION = re.compile(r"(?<![\w.])v?\d+\.\d+(?:\.\d+)*(?:rc\d+)?(?![\w])")
_TICK = re.compile(r"`([^`\n]{2,60})`")
_DOTTED = re.compile(r"\b[A-Za-z_]\w*(?:[._][A-Za-z_]\w*)+(?:\(\))?")
_CAPS = re.compile(r"\b[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+\b")
_CAMEL = re.compile(r"\b[a-z]+(?:[A-Z][a-z0-9]+)+\b")
MAX_MISSING = 8


def terms(answer: str) -> list[str]:
    found: dict[str, None] = {}
    for rx in (_TICK, _VERSION, _CAPS, _DOTTED, _CAMEL):
        for m in rx.finditer(answer):
            t = (m.group(1) if rx is _TICK else m.group(0)).strip().rstrip(".,;:)")
            if len(t) >= 3 and not t.isdigit():
                found.setdefault(t, None)
    names = [t for t in found if not re.fullmatch(r"[A-Z][A-Za-z]+\.(?:js|py|io)", t)]  # product names (Node.js), not code
    return [t for t in names if not any(t != o and t in o for o in names)]  # `createServer` inside `tls.createServer`


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace("`", ""))


def check(answer: str, passages: list[str]) -> dict | None:
    """{"checked": n, "found": k, "missing": [...]} or None when the answer names nothing specific to check."""
    ts = terms(answer)
    if not ts:
        return None
    haystack = _norm("\n".join(passages))
    missing = []
    for t in ts:
        bare = _norm(t.lstrip("vV") if _VERSION.fullmatch(t) else t)
        if bare not in haystack:
            missing.append(t)
    return {"checked": len(ts), "found": len(ts) - len(missing), "missing": missing[:MAX_MISSING]}
