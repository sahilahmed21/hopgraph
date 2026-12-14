"""The subset of npm semver the rules need: parse a version, and test a version against a range.

Supported range forms: exact, ^, ~, >, >=, <, <=, =, x/X/* wildcards, hyphen ranges, comparator sets joined by spaces and
alternatives joined by ||. Pre-release versions are compared by their numeric core only (shortcut: an installed pre-release
is rare in the sampled repos; upgrade to full semver precedence if the rules start to depend on it).
An unparseable range raises ValueError: a rule must abstain, not guess."""
from __future__ import annotations

import re

_V = re.compile(r"^[vV=]?\s*(\d+)(?:\.(\d+|[xX*]))?(?:\.(\d+|[xX*]))?(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def parse(v: str) -> tuple[int, int, int]:
    m = _V.match(v.strip())
    if not m or any(g and g in "xX*" for g in m.groups()[1:3]):
        raise ValueError(f"not a version: {v!r}")
    return int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0)


def _partial(s: str):
    """(major, minor|None, patch|None) of a possibly partial version such as `1`, `1.2`, `1.x`."""
    m = _V.match(s.strip())
    if not m:
        raise ValueError(f"not a version: {s!r}")
    g = [None if (x is None or x in "xX*") else int(x) for x in (m.group(1), m.group(2), m.group(3))]
    return tuple(g)


def _caret(p):
    M, m, pa = p[0], p[1] or 0, p[2] or 0
    if M > 0 or p[1] is None:
        return (M, m, pa), (M + 1, 0, 0)
    if m > 0 or p[2] is None:
        return (M, m, pa), (M, m + 1, 0)
    return (M, m, pa), (M, m, pa + 1)


def _tilde(p):
    M, m, pa = p[0], p[1] or 0, p[2] or 0
    return ((M, m, pa), (M, m + 1, 0)) if p[1] is not None else ((M, 0, 0), (M + 1, 0, 0))


def _bounds(token: str):
    """One comparator token as a list of (op, version) constraints."""
    t = token.strip()
    if t in ("", "*", "x", "X", "latest"):
        return []
    for op in (">=", "<=", ">", "<", "="):
        if t.startswith(op):
            p = _partial(t[len(op):])
            lo = (p[0], p[1] or 0, p[2] or 0)
            if op == ">" and p[2] is None:
                return [(">=", (p[0], (p[1] or 0) + 1, 0)) if p[1] is not None else (">=", (p[0] + 1, 0, 0))]
            if op == "<=" and p[2] is None:
                return [("<", (p[0], (p[1] or 0) + 1, 0)) if p[1] is not None else ("<", (p[0] + 1, 0, 0))]
            return [("==" if op == "=" else op, lo)] if op != "=" or p[2] is not None else _wild(p)
    if t.startswith("^"):
        lo, hi = _caret(_partial(t[1:]))
        return [(">=", lo), ("<", hi)]
    if t.startswith("~"):
        lo, hi = _tilde(_partial(t[1:]))
        return [(">=", lo), ("<", hi)]
    p = _partial(t)
    return _wild(p)


def _wild(p):
    if p[1] is None:
        return [(">=", (p[0], 0, 0)), ("<", (p[0] + 1, 0, 0))]
    if p[2] is None:
        return [(">=", (p[0], p[1], 0)), ("<", (p[0], p[1] + 1, 0))]
    return [("==", (p[0], p[1], p[2]))]


def _ok(v, cons) -> bool:
    for op, c in cons:
        if (op == ">=" and not v >= c) or (op == ">" and not v > c) or (op == "<" and not v < c) \
                or (op == "<=" and not v <= c) or (op == "==" and v != c):
            return False
    return True


def satisfies(version: str, rng: str) -> bool:
    v = parse(version)
    for alt in rng.split("||"):
        alt = re.sub(r"\s+-\s+", " - ", alt.strip())
        if " - " in alt:
            a, b = alt.split(" - ", 1)
            pa, pb = _partial(a), _partial(b)
            cons = [(">=", (pa[0], pa[1] or 0, pa[2] or 0))]
            cons += [("<", (pb[0], (pb[1] or 0) + 1, 0) if pb[1] is not None and pb[2] is None else (pb[0] + 1, 0, 0))] if pb[2] is None \
                else [("<=", (pb[0], pb[1], pb[2]))]
        else:
            cons = []
            for tok in re.findall(r"(?:>=|<=|>|<|=|\^|~)?\s*[vV]?[\w.*-]+", alt):
                cons += _bounds(tok.replace(" ", ""))
        if _ok(v, cons):
            return True
    return False
