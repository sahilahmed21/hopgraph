"""Scoring and paired statistics (C5). Pure functions, no I/O."""
from __future__ import annotations

import math
import random
import re
import string
from collections import Counter

_ARTICLES = re.compile(r"\b(a|an|the)\b")
_PUNCT = set(string.punctuation)


def normalize(s: str) -> str:
    """SQuAD normalisation: lowercase, strip punctuation and articles, collapse whitespace."""
    s = "".join(ch for ch in s.lower() if ch not in _PUNCT)
    return " ".join(_ARTICLES.sub(" ", s).split())


def em(pred: str, golds: list[str]) -> float:
    p = normalize(pred)
    return float(any(p == normalize(g) for g in golds))


def _f1(pred: str, gold: str) -> float:
    p, g = normalize(pred).split(), normalize(gold).split()
    if not p or not g:
        return float(p == g)
    common = sum((Counter(p) & Counter(g)).values())
    if common == 0:
        return 0.0
    prec, rec = common / len(p), common / len(g)
    return 2 * prec * rec / (prec + rec)


def f1(pred: str, golds: list[str]) -> float:
    return max(_f1(pred, g) for g in golds)


def evidence(retrieved: list[str], gold: list[str]) -> tuple[float, int]:
    """(recall of gold pids in the context, 1 if all gold pids are present)."""
    hit = len(set(gold) & set(retrieved))
    return hit / len(gold), int(hit == len(set(gold)))


def percentile(xs: list[float], q: float) -> float:
    if not xs:
        return float("nan")
    s = sorted(xs)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def paired_bootstrap(a: list[float], b: list[float], *, n: int = 10_000, seed: int = 0) -> dict:
    """Mean of (a - b) over paired questions with a 95% percentile bootstrap CI."""
    if len(a) != len(b) or not a:
        raise ValueError("need two equal-length, non-empty paired samples")
    d = [x - y for x, y in zip(a, b)]
    rng = random.Random(seed)
    m = len(d)
    means = sorted(sum(d[rng.randrange(m)] for _ in range(m)) / m for _ in range(n))
    return {"diff": sum(d) / m, "lo": means[int(0.025 * n)], "hi": means[int(0.975 * n) - 1], "n": m}


def mcnemar_exact(a: list[float], b: list[float]) -> dict:
    """Two-sided exact McNemar on paired binary outcomes (a vs b)."""
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    k, n = min(only_a, only_b), only_a + only_b
    p = 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
    return {"only_a": only_a, "only_b": only_b, "p": p}
