"""2WikiMultiHopQA loader: freeze a fixed-seed sample of the dev split into the same files as `proveit.data`.

Reads : data2wiki/raw/dev.jsonl (made once from the parquet mirror by `fetch_raw`; one JSON row per question with
        `_id, type, question, answer, context [[title, [sentences]]], supporting_facts [[title, sent_id]]`)
Writes: <out>/questions.jsonl, <out>/corpus.jsonl, <out>/manifest.json (same schema as the MuSiQue loader)

Notes: test labels are hidden, so the sample comes from dev; every question here goes to split "eval" and no tuning is
done on it (the DSGE setting is frozen from MuSiQue tune). Questions whose context has two paragraphs with the same
title are dropped, because gold paragraphs are identified by title. `hops` is the number of gold paragraphs (2 or 4).
"""
from __future__ import annotations

import json
import random
import urllib.request
from pathlib import Path

from .data import _write_jsonl, pid_of

DATASET = "2WikiMultihopQA"
URL = "https://huggingface.co/datasets/xanhho/2WikiMultihopQA/resolve/main/dev.parquet"


def fetch_raw(dest: Path) -> int:
    """Download dev.parquet once and write it as JSON lines. Needs pyarrow (`pip install -e .[data]`)."""
    import pyarrow.parquet as pq  # lazy: only this one-time conversion needs it

    dest.parent.mkdir(parents=True, exist_ok=True)
    pq_path = dest.with_suffix(".parquet")
    urllib.request.urlretrieve(URL, pq_path)
    t = pq.read_table(pq_path)
    cols = {c: t.column(c).to_pylist() for c in ("_id", "type", "question", "answer", "context", "supporting_facts")}
    n = t.num_rows
    with dest.open("w", encoding="utf-8") as f:
        for i in range(n):
            f.write(json.dumps({"_id": cols["_id"][i], "type": cols["type"][i], "question": cols["question"][i],
                                "answer": cols["answer"][i], "context": json.loads(cols["context"][i]),
                                "supporting_facts": json.loads(cols["supporting_facts"][i])}, ensure_ascii=False) + "\n")
    return n


def _usable(r: dict) -> bool:
    titles = [t for t, _ in r["context"]]
    return len(set(titles)) == len(titles) and bool(r.get("answer")) and all(t in titles for t, _ in r["supporting_facts"])


def build(rows: list[dict], n: int, seed: int, exclude: frozenset[str] = frozenset()) -> tuple[list[dict], list[dict]]:
    usable = sorted((r for r in rows if _usable(r) and r["_id"] not in exclude), key=lambda r: r["_id"])
    if n > len(usable):
        raise ValueError(f"asked for {n} questions, only {len(usable)} usable rows")
    picked = random.Random(seed).sample(usable, n)
    corpus: dict[str, dict] = {}
    questions = []
    for r in picked:
        by_title, pids = {}, []
        for title, sents in r["context"]:
            text = " ".join(sents)
            pid = pid_of(title, text)
            corpus.setdefault(pid, {"pid": pid, "title": title, "text": text})
            by_title[title] = pid
            pids.append(pid)
        gold = list(dict.fromkeys(by_title[t] for t, _ in r["supporting_facts"]))
        questions.append({"id": r["_id"], "question": r["question"], "answer": r["answer"], "aliases": [r["answer"]],
                          "gold_pids": gold, "pids": pids, "hops": len(gold), "type": r["type"], "split": "eval"})
    questions.sort(key=lambda q: q["id"])
    return questions, sorted(corpus.values(), key=lambda c: c["pid"])


def make_data(raw: Path, out: Path, n: int, seed: int, exclude: list[Path] = ()) -> dict:
    """`exclude`: questions.jsonl files of earlier samples; their ids are never drawn again (fresh confirmation sample)."""
    if not raw.exists():
        fetch_raw(raw)
    rows = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines() if line]
    ex = frozenset(json.loads(line)["id"] for f in exclude for line in f.read_text(encoding="utf-8").splitlines() if line)
    questions, corpus = build(rows, n, seed, ex)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "dataset": DATASET, "split_source": "dev", "seed": seed, "n_tune": 0, "n_eval": n,
        "n_questions": len(questions), "n_paragraphs": len(corpus),
        "hops": {str(h): sum(q["hops"] == h for q in questions) for h in sorted({q["hops"] for q in questions})},
        "types": {t: sum(q["type"] == t for q in questions) for t in sorted({q["type"] for q in questions})},
        "sha256": {"questions.jsonl": _write_jsonl(out / "questions.jsonl", questions),
                   "corpus.jsonl": _write_jsonl(out / "corpus.jsonl", corpus)},
    }
    if ex:  # only for fresh samples, so the original manifest stays byte-identical
        manifest["excluded_ids"] = len(ex)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest
