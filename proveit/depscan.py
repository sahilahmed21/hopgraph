"""Pull the removal, deprecation and breaking-change lines out of stored release notes (scripts/make_deps.py).

Reads only the VersionQA-Software corpus rows (full release-note chunks). A line counts when its own text says so
(`deprecated`, `removed`, `no longer supported`, ...) or when it is a bullet under a heading that says so
(`Deprecations`, `Expired deprecations`, `Backwards incompatible changes`). Keyword matching: it can miss a change
that is described without those words, and it can include a line that only mentions one. The page says so.
"""
from __future__ import annotations

import re
from collections import defaultdict

REMOVED = re.compile(r"\b(removed?|removal|no longer (?:supported|available|works?)|drop(?:s|ped)? support|"
                     r"end[- ]of[- ]life|expired)\b", re.I)
DEPRECATED = re.compile(r"\bdeprecat\w*", re.I)
BREAKING = re.compile(r"\b(breaking|backwards?[- ]incompatib\w*|incompatible change|behaviou?r change[sd]?)\b", re.I)
HEAD_KIND = [(re.compile(r"deprecat", re.I), "deprecated"),
             (re.compile(r"remov|expired|dropped", re.I), "removed"),
             (re.compile(r"breaking|incompatib|backwards", re.I), "breaking")]
MAX_PER_VERSION, MAX_CHARS = 12, 260
_SOURCE = re.compile(r"^Source:\s*(https?://\S+)", re.M)
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
_CLEAN = re.compile(r"\[([^\]]+)\]\([^)]*\)")  # markdown link -> its text


def _clean(line: str) -> str:
    line = _CLEAN.sub(r"\1", _BULLET.sub("", line)).replace("`", "").strip()
    return re.sub(r"\s+", " ", line.replace("\ufffd", ""))


def classify(line: str) -> str | None:
    if DEPRECATED.search(line):
        return "deprecated"
    if REMOVED.search(line):
        return "removed"
    if BREAKING.search(line):
        return "breaking"
    return None


def _items(text: str) -> list[tuple[str, bool, str | None]]:
    """(paragraph or bullet text, is_bullet, heading kind) in reading order. Hard-wrapped lines are joined."""
    items: list[tuple[str, bool, str | None]] = []
    cur: list[str] = []
    bullet, section = False, None

    def flush():
        nonlocal cur, bullet
        if cur:
            items.append((_clean(" ".join(cur)), bullet, section))
        cur, bullet = [], False

    for raw in text.split("\n"):
        if not raw.strip():
            flush()
        elif raw.lstrip().startswith("#"):
            flush()
            title = raw.lstrip("# ").strip()
            section = next((k for rx, k in HEAD_KIND if rx.search(title)), None)
        elif _BULLET.match(raw):
            flush()
            cur, bullet = [raw], True
        else:
            cur.append(raw)
    flush()
    return items


def _sentence(item: str) -> str:
    """The sentence of an item that carries the keyword (the item itself if none does), capped."""
    for part in re.split(r"(?<=[.!?])\s+", item):
        if classify(part):
            return part[:MAX_CHARS]
    return item[:MAX_CHARS]


def scan(text: str) -> list[dict]:
    """Findings in one release-note chunk, in reading order: {"k": kind, "s": sentence}."""
    out, seen = [], set()
    for item, bullet, section in _items(text):
        if len(item) < 40 or item.startswith(("Source:", "Version:")):
            continue
        kind = classify(item) or (section if bullet else None)
        if not kind:
            continue
        s = _sentence(item)
        if s not in seen:
            seen.add(s)
            out.append({"k": kind, "s": s})
    return out


def build(rows: list[dict]) -> dict:
    """{project: {version: {"u": source url, "x": [findings]}}} for the release-note (`changelog/`) families."""
    chunks: dict[tuple[str, str], list[str]] = defaultdict(list)
    for r in rows:
        if r["family"].startswith("changelog/") and not r["pid"].startswith("chg"):
            chunks[(r["project"], r["version"])].append(r["text"])
    out: dict[str, dict] = {}
    for (project, version), parts in sorted(chunks.items()):
        text = "\n".join(parts)
        found = scan(text)[:MAX_PER_VERSION]
        src = _SOURCE.search(text)
        out.setdefault(project, {})[version] = {"u": src.group(1) if src else "", "x": found}
    return out
