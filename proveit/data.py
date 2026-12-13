"""C2 `make data`: freeze questions and corpus from MuSiQue dev.

Reads : data/raw/musique_validation.jsonl (downloaded once from the HF datasets-server rows API)
Writes: data/questions.jsonl, data/corpus.jsonl, data/manifest.json
Only answerable questions are used. The official test labels are hidden, so the split is made inside dev;
whether that is acceptable is an open question for the organisers (see docs/components/C2-ingestion.md).
"""
from __future__ import annotations

import hashlib
import json
import random
import urllib.request
from pathlib import Path

DATASET = "dgslibisey/MuSiQue"
ROWS_URL = ("https://datasets-server.huggingface.co/rows?dataset=dgslibisey%2FMuSiQue"
            "&config=default&split=validation&offset={offset}&length={length}")
PAGE = 100


def pid_of(title: str, text: str) -> str:
    return hashlib.sha1(f"{title}\n{text}".encode("utf-8")).hexdigest()[:16]


def fetch_raw(dest: Path) -> int:
    """Download the whole validation split once. Returns the row count."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    n, total, offset = 0, None, 0
    with tmp.open("w", encoding="utf-8") as f:
        while total is None or offset < total:
            with urllib.request.urlopen(ROWS_URL.format(offset=offset, length=PAGE), timeout=120) as r:
                d = json.load(r)
            total = d["num_rows_total"]
            if not d["rows"]:
                raise RuntimeError(f"empty page at offset {offset} of {total}")
            for row in d["rows"]:
                f.write(json.dumps(row["row"], ensure_ascii=False) + "\n")
                n += 1
            offset += len(d["rows"])
    tmp.replace(dest)
    return n


def hops_of(qid: str) -> int:
    return int(qid.split("hop", 1)[0])


def build(rows: list[dict], n_tune: int, n_eval: int, seed: int) -> tuple[list[dict], list[dict]]:
    answerable = sorted((r for r in rows if r.get("answerable")), key=lambda r: r["id"])
    if n_tune + n_eval > len(answerable):
        raise ValueError(f"asked for {n_tune + n_eval} questions, only {len(answerable)} answerable rows")
    picked = random.Random(seed).sample(answerable, n_tune + n_eval)
    corpus: dict[str, dict] = {}
    questions: list[dict] = []
    for i, r in enumerate(picked):
        pids, gold = [], []
        for p in r["paragraphs"]:
            pid = pid_of(p["title"], p["paragraph_text"])
            corpus.setdefault(pid, {"pid": pid, "title": p["title"], "text": p["paragraph_text"]})
            pids.append(pid)
            if p["is_supporting"]:
                gold.append(pid)
        if not gold:
            raise ValueError(f"{r['id']}: no supporting paragraph")
        questions.append({
            "id": r["id"], "question": r["question"], "answer": r["answer"],
            "aliases": sorted({r["answer"], *r.get("answer_aliases", [])}),
            "gold_pids": gold, "pids": pids, "hops": hops_of(r["id"]),
            "split": "tune" if i < n_tune else "eval",
        })
    missing = {g for q in questions for g in q["gold_pids"]} - corpus.keys()
    if missing:
        raise ValueError(f"gold pids missing from corpus: {sorted(missing)[:3]}")
    questions.sort(key=lambda q: q["id"])
    return questions, sorted(corpus.values(), key=lambda c: c["pid"])


def _write_jsonl(path: Path, items: list[dict]) -> str:
    data = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in items).encode("utf-8")
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def make_data(raw: Path, out: Path, n_tune: int, n_eval: int, seed: int) -> dict:
    if not raw.exists():
        fetch_raw(raw)
    rows = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines() if line]
    questions, corpus = build(rows, n_tune, n_eval, seed)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "dataset": DATASET, "split_source": "validation", "seed": seed, "n_tune": n_tune, "n_eval": n_eval,
        "n_questions": len(questions), "n_paragraphs": len(corpus),
        "hops": {str(h): sum(q["hops"] == h for q in questions) for h in sorted({q["hops"] for q in questions})},
        "sha256": {"questions.jsonl": _write_jsonl(out / "questions.jsonl", questions),
                   "corpus.jsonl": _write_jsonl(out / "corpus.jsonl", corpus)},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest
