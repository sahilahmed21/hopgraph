"""MultiHop-RAG loader (news articles, 2,556 queries; Tang and Yang 2024, ODC-By): a seeded, budget-capped subset in the
same files as `proveit.data`.

Reads : <raw>/MultiHopRAG.json and <raw>/corpus.json (downloaded once from the Hugging Face dataset yixuantt/MultiHopRAG)
Writes: <out>/questions.jsonl, <out>/corpus.jsonl, <out>/manifest.json (same schema as the other loaders)

The dataset has no official split, so the split is ours (seeded, `bench/prereg-mhrag.md`). The rule never looks at any model,
retrieval or graph result:
  1. Drop null queries (their answer is "Insufficient information."; the fixed reader prompt cannot abstain, and a retrieval
     arm cannot be scored on them) and queries whose evidence fact is not found verbatim in one chunk.
  2. Walk the rest in seeded random order; keep a question while the chunks of all the articles kept so far stay within
     `max_chunks` (the extraction budget). Articles overlap heavily across questions, so this keeps about a thousand questions.
  3. Split the kept questions into `n_tune` (stratified by query type, seeded) and the rest ("eval", every one of them).
Each chunk is up to ~120 words, cut on paragraph breaks, and its title carries source, date and headline for every arm.
`hops` is the number of distinct gold chunks; `type` is the dataset's own query type.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import urllib.request
from pathlib import Path

from .data import _write_jsonl, pid_of

DATASET = "MultiHop-RAG (yixuantt/MultiHopRAG)"
BASE = "https://huggingface.co/datasets/yixuantt/MultiHopRAG/resolve/main/"
FILES = ("MultiHopRAG.json", "corpus.json")
CHUNK_WORDS = 120
_NON = re.compile(r"\W+")


def fetch_raw(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        urllib.request.urlretrieve(BASE + name, dest / name)


def _norm(s: str) -> str:
    return _NON.sub(" ", s.lower()).strip()


def chunk_article(a: dict) -> list[dict]:
    """Paragraph-aligned chunks of about CHUNK_WORDS words; a long paragraph stays whole. Title = source, date, headline."""
    title = f"{a['source']}, {a['published_at'][:10]}, {a['title']}"
    out, cur, n = [], [], 0
    for p in [p.strip() for p in re.split(r"\n+", a["body"]) if p.strip()]:
        w = len(p.split())
        if cur and n + w > CHUNK_WORDS:
            out.append(" ".join(cur))
            cur, n = [], 0
        cur.append(p)
        n += w
    if cur:
        out.append(" ".join(cur))
    return [{"pid": pid_of(title, t), "title": title, "text": t} for t in out]


def qid_of(query: str) -> str:
    return "mh" + hashlib.sha1(query.encode("utf-8")).hexdigest()[:12]


def build(queries: list[dict], articles: list[dict], *, seed: int, max_chunks: int, n_tune: int) -> tuple[list[dict], list[dict], dict]:
    chunks = {a["url"]: chunk_article(a) for a in sorted(articles, key=lambda a: a["url"])}
    stats = {"null_dropped": 0, "unmatched_dropped": 0, "unknown_article_dropped": 0}
    cand = []
    for x in sorted(queries, key=lambda x: qid_of(x["query"])):
        if x["question_type"] == "null_query" or not x["evidence_list"]:
            stats["null_dropped"] += 1
            continue
        gold, arts, bad = [], [], None
        for e in x["evidence_list"]:
            cs = chunks.get(e["url"])
            if cs is None:
                bad = "unknown_article_dropped"
                break
            hit = [c["pid"] for c in cs if _norm(e["fact"]) in _norm(c["text"])]
            if not hit:
                bad = "unmatched_dropped"
                break
            gold += hit
            arts.append(e["url"])
        if bad:
            stats[bad] += 1
            continue
        cand.append((x, list(dict.fromkeys(gold)), list(dict.fromkeys(arts))))
    random.Random(seed).shuffle(cand)
    used: set[str] = set()
    total = 0
    kept = []
    for x, gold, arts in cand:
        add = sum(len(chunks[u]) for u in arts if u not in used)
        if total + add <= max_chunks:
            used |= set(arts)
            total += add
            kept.append((x, gold, arts))
    if n_tune > len(kept) or not kept:
        raise ValueError(f"{len(kept)} questions fit in {max_chunks} chunks; cannot take {n_tune} for tuning")
    by_type: dict[str, list[int]] = {}
    for i, (x, _, _) in enumerate(kept):
        by_type.setdefault(x["question_type"], []).append(i)
    tune: set[int] = set()
    rng = random.Random(seed + 1)
    quota = {t: n_tune * len(ix) / len(kept) for t, ix in by_type.items()}
    take = {t: int(v) for t, v in quota.items()}
    for t in sorted(quota, key=lambda t: (-(quota[t] - take[t]), t))[: n_tune - sum(take.values())]:
        take[t] += 1
    for t, ix in sorted(by_type.items()):
        tune |= set(rng.sample(ix, take[t]))
    questions = []
    for i, (x, gold, arts) in enumerate(kept):
        pids = [c["pid"] for u in arts for c in chunks[u]]
        questions.append({"id": qid_of(x["query"]), "question": x["query"], "answer": x["answer"], "aliases": [x["answer"]],
                          "gold_pids": gold, "pids": pids, "hops": len(gold), "type": x["question_type"],
                          "split": "tune" if i in tune else "eval"})
    questions.sort(key=lambda q: q["id"])
    corpus = {c["pid"]: c for u in used for c in chunks[u]}
    stats.update(eligible=len(cand), kept=len(kept), articles=len(used))
    return questions, sorted(corpus.values(), key=lambda c: c["pid"]), stats


def make_data(raw: Path, out: Path, *, seed: int, max_chunks: int, n_tune: int) -> dict:
    if not all((raw / f).exists() for f in FILES):
        fetch_raw(raw)
    queries = json.loads((raw / FILES[0]).read_text(encoding="utf-8"))
    articles = json.loads((raw / FILES[1]).read_text(encoding="utf-8"))
    questions, corpus, stats = build(queries, articles, seed=seed, max_chunks=max_chunks, n_tune=n_tune)
    out.mkdir(parents=True, exist_ok=True)
    count = lambda split, key: {k: sum(q[key] == k and q["split"] == split for q in questions)
                                for k in sorted({q[key] for q in questions})}
    manifest = {
        "dataset": DATASET, "license": "ODC-By", "seed": seed, "max_chunks": max_chunks, "n_tune": n_tune,
        "n_questions": len(questions), "n_eval": sum(q["split"] == "eval" for q in questions), "n_paragraphs": len(corpus),
        "types_tune": count("tune", "type"), "types_eval": count("eval", "type"), "selection": stats,
        "raw_sha256": {f: hashlib.sha256((raw / f).read_bytes()).hexdigest() for f in FILES},
        "sha256": {"questions.jsonl": _write_jsonl(out / "questions.jsonl", questions),
                   "corpus.jsonl": _write_jsonl(out / "corpus.jsonl", corpus)},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest
