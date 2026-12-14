"""VersionQA-Software loader (VersionRAG/VersionQA-Software on Hugging Face, official `test` split, 869 questions).

Reads : a checkout of the dataset repo (corpus/**.md, evaluation/evaluation_set.csv) at a pinned revision
Writes: questions.jsonl, corpus.jsonl, manifest.json (hashes, counts per split and type)

Every document version becomes paragraph-aligned chunks of at most CHUNK_CHARS characters. Every chunk carries the
same header (project, document, version) for every arm, so no arm gets metadata the others lack. A chunk's `key`
is the hash of (family, text): chunks with the same key in different versions of one document are the same text.

Repeated question texts (628 distinct texts back 869 rows) stay together in one split and share a `group` id, so a
repeat can never leak from dev into test and the statistics can resample whole groups.

The dataset ships only a `test` split. We hold out a seeded, type-stratified `dev` slice of it for choosing settings;
the rest is `test`. The organizer allowed this for benchmarks without a development split.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

DATASET = "VersionRAG/VersionQA-Software"
REVISION = "6b76a11a2337597adf555c2d953a0432b0d17634"
LICENSE = "questions and gold CC BY 4.0; corpus under per-file open-source licences (LICENSES.md)"
CHUNK_CHARS = 1000

_VERSION_LINE = re.compile(r"^Version:\s*(.+?)\s*$", re.M)
_FILE_VERSION = re.compile(r"[_-](v?[0-9][0-9A-Za-z.\-]*)\.md$")


def version_key(v: str) -> list:
    """Sort key for release labels: numeric parts compare as numbers; words (humble, iron) sort after numbers."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"[.\-_]", v.lstrip("v")) if x]


def parse_doc(rel: str, text: str) -> dict:
    """rel is the path under corpus/, e.g. `docs/pandas/merge/merge_20.md`."""
    parts = rel.split("/")
    kind, group = parts[0], parts[1]
    project = re.sub(r"_(releases|whatsnew)$", "", group).replace("nvidia_", "")
    family = "/".join(parts[:-1])
    m = _VERSION_LINE.search(text[:3000])
    if m:
        version = m.group(1)
    else:
        f = _FILE_VERSION.search(parts[-1])
        version = f.group(1) if f else parts[-1]
    return {"kind": kind, "project": project, "family": family, "version": version.lstrip("v") or version, "text": text}


def chunk_text(text: str) -> list[str]:
    """Paragraphs joined up to CHUNK_CHARS; a paragraph longer than the limit is cut on line boundaries."""
    out, cur, n = [], [], 0
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        pieces = [para]
        if len(para) > CHUNK_CHARS:
            pieces, buf = [], ""
            for line in para.split("\n"):
                if buf and len(buf) + len(line) + 1 > CHUNK_CHARS:
                    pieces.append(buf)
                    buf = ""
                buf = f"{buf}\n{line}" if buf else line
            if buf:
                pieces.append(buf)
        for p in pieces:
            if cur and n + len(p) > CHUNK_CHARS:
                out.append("\n\n".join(cur))
                cur, n = [], 0
            cur.append(p)
            n += len(p) + 2
    if cur:
        out.append("\n\n".join(cur))
    return out


def header(d: dict) -> str:
    return f"[{d['project']} | {d['family'].split('/', 1)[1]} | version {d['version']}]"


def build_corpus(docs: list[dict]) -> list[dict]:
    rows = []
    for d in sorted(docs, key=lambda d: (d["family"], version_key(d["version"]), d["version"])):
        h = header(d)
        for i, t in enumerate(chunk_text(d["text"])):
            key = hashlib.sha1(f"{d['family']}\n{t}".encode("utf-8")).hexdigest()[:16]
            pid = hashlib.sha1(f"{d['family']}\n{d['version']}\n{i}\n{t}".encode("utf-8")).hexdigest()[:16]
            rows.append({"pid": pid, "title": h, "text": t, "project": d["project"], "family": d["family"],
                         "version": d["version"], "key": key})
    return rows


def qid_of(question: str) -> str:
    """Id of a question TEXT: the group shared by every row that repeats it."""
    return "vq" + hashlib.sha1(question.encode("utf-8")).hexdigest()[:12]


def row_id(question: str, answer: str, occurrence: int) -> str:
    return "vr" + hashlib.sha1(f"{question}\n{answer}\n{occurrence}".encode("utf-8")).hexdigest()[:12]


def split_questions(rows: list[dict], *, seed: int, n_dev: int) -> list[dict]:
    """Seeded draw of whole groups (identical question texts) per type until each type holds its quota of rows
    (largest remainder of n_dev * share). Quotas are rows; a group may overshoot its quota by its size.
    The draw is deterministic given the seed. Rows of a drawn group are `dev`, all others `test`."""
    if not rows or not 0 <= n_dev <= len(rows):
        raise ValueError(f"cannot take {n_dev} dev questions from {len(rows)}")
    by_type: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in sorted(rows, key=lambda r: r["id"]):
        by_type[r["type"]][r["group"]].append(r)
    quota = {t: n_dev * sum(len(g) for g in gs.values()) / len(rows) for t, gs in by_type.items()}
    take = {t: int(q) for t, q in quota.items()}
    for t in sorted(quota, key=lambda t: (-(quota[t] - take[t]), t))[: n_dev - sum(take.values())]:
        take[t] += 1
    rng = random.Random(seed + 1)
    dev: set[str] = set()
    for t in sorted(by_type):
        groups = sorted(by_type[t])
        rng.shuffle(groups)
        got = 0
        for g in groups:
            if got >= take[t]:
                break
            dev.add(g)
            got += len(by_type[t][g])
    return [dict(r, split="dev" if r["group"] in dev else "test") for r in sorted(rows, key=lambda r: r["id"])]


def read_repo(repo: Path) -> tuple[list[dict], list[dict]]:
    corpus_root = repo / "corpus"
    docs = []
    for p in sorted(corpus_root.rglob("*.md")):
        docs.append(parse_doc(p.relative_to(corpus_root).as_posix(), p.read_text(encoding="utf-8", errors="ignore")))
    qs, seen = [], Counter()
    with open(repo / "evaluation" / "evaluation_set.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            k = (r["Question"], r["Answer"])
            seen[k] += 1
            qs.append({"id": row_id(r["Question"], r["Answer"], seen[k]), "group": qid_of(r["Question"]),
                       "question": r["Question"], "answer": r["Answer"], "type": r["Type"]})
    return docs, qs


def make_data(repo: Path, out: Path, *, seed: int, n_dev: int) -> dict:
    docs, qs = read_repo(repo)
    corpus = build_corpus(docs)
    questions = split_questions(qs, seed=seed, n_dev=n_dev)
    out.mkdir(parents=True, exist_ok=True)
    blobs = {}
    for name, rows in (("corpus.jsonl", corpus), ("questions.jsonl", questions)):
        b = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8")
        (out / name).write_bytes(b)
        blobs[name] = hashlib.sha256(b).hexdigest()
    manifest = {
        "dataset": DATASET, "revision": REVISION, "license": LICENSE, "seed": seed, "n_dev": n_dev,
        "documents": len(docs), "chunks": len(corpus), "distinct_texts": len({c["key"] for c in corpus}),
        "projects": sorted({d["project"] for d in docs}),
        "questions": {s: dict(Counter(q["type"] for q in questions if q["split"] == s)) for s in ("dev", "test")},
        "rows": len(questions), "distinct_texts_questions": len({q["group"] for q in questions}),
        "groups_per_split": {s: len({q["group"] for q in questions if q["split"] == s}) for s in ("dev", "test")},
        "sha256": blobs,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest
