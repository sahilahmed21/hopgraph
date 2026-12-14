"""Live Q&A over a slice of VersionQA-Software, held in memory (no HydraDB: it OOMs near 20 version-inserts in 512 MiB).

Slice file (.npz): `vectors` float16 (n, dim), `rows` one JSON string (list of corpus/change rows, same order).
Retrieval is the measured `graph-dict` arm (proveit.vqs.Scoped over graph_scope(DictIndex(...))): bench/report-vqs-*.md
shows it ties a plain metadata filter, so this is version-scoped retrieval, not a claim that the graph beats a filter.
The vector side is plain dense retrieval over the same chunks. Questions that name a version the corpus lacks are
refused on the scoped side before any model call.
"""
from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np

from . import vqs
from .app import Service
from .retrievers import Bm25, Dense


def save_slice(path: str | Path, rows: list[dict], vectors: np.ndarray, examples: list[dict] | None = None) -> None:
    np.savez_compressed(path, vectors=np.asarray(vectors, dtype=np.float16), rows=np.asarray(json.dumps(rows)),
                        examples=np.asarray(json.dumps(examples or [])))


def load_examples(path: str | Path) -> list[dict]:
    with np.load(path, allow_pickle=False) as z:
        return json.loads(str(z["examples"])) if "examples" in z.files else []


def load_slice(path: str | Path) -> tuple[list[dict], np.ndarray]:
    with np.load(path, allow_pickle=False) as z:  # downloaded data: never unpickle
        rows, vec = json.loads(str(z["rows"])), z["vectors"]
    if vec.ndim != 2 or vec.shape[0] != len(rows):
        raise ValueError(f"slice has {len(rows)} rows but vectors {vec.shape}")
    return rows, vec


def fetch_slice(url: str, sha256: str, dest: str | Path, *, opener=urllib.request.urlopen, max_bytes: int = 120_000_000) -> None:
    """Download the slice over https and keep it only if its sha256 matches (it is untrusted until then)."""
    if not url.startswith("https://"):
        raise ValueError("slice url must be https")
    h, size, dest = hashlib.sha256(), 0, Path(dest)
    tmp = dest.with_suffix(".part")
    with opener(url, timeout=60) as r, tmp.open("wb") as f:
        while chunk := r.read(1 << 20):
            size += len(chunk)
            if size > max_bytes:
                tmp.unlink()
                raise ValueError("slice too large")
            h.update(chunk)
            f.write(chunk)
    if h.hexdigest() != sha256.lower():
        tmp.unlink()
        raise ValueError(f"slice sha256 {h.hexdigest()} does not match")
    tmp.replace(dest)


def _covers(label: str, token: str) -> bool:
    """A corpus version label covers a question token: same, a prefix of it (`1.21` of `1.21.0`, `1.0.0` of `1.0.0rc5`),
    or a series label (`4.x` covers `4.2.1`)."""
    return (label == token or label.startswith(token + ".") or label.startswith(token + "rc")
            or (label.endswith(".x") and token.startswith(label[:-1])))


def unknown_versions(question: str, reg: dict[str, list[str]]) -> list[str]:
    """Dotted version tokens in the question that no named project has. A bare number (`22`) is not a claim we can refute."""
    ql = question.lower()
    projects = {p for p, rx in vqs.PROJECT_RX.items() if p in reg and vqs.re.search(rx, ql)}
    if not projects:
        return []
    known = {vqs.norm_version(v) for p in projects for v in reg[p]}
    out: list[str] = []
    for tok in vqs._VERSION_TOKEN.findall(ql):
        t = vqs.norm_version(tok)
        if "." not in t or t in out or any(_covers(k, t) for k in known):
            continue
        out.append(t)
    return out


def refusal(question: str, reg: dict[str, list[str]]) -> dict | None:
    bad = unknown_versions(question, reg)
    if not bad:
        return None
    ql = question.lower()
    named = [p for p, rx in vqs.PROJECT_RX.items() if p in reg and vqs.re.search(rx, ql)]
    have = "; ".join(f"{p}: {len(reg[p])} versions, {reg[p][0]} to {reg[p][-1]}" for p in sorted(named))
    return {"answer": f"Not covered: {', '.join(bad)} is not a version in this corpus ({have}). "
                      "Refusing instead of guessing.",
            "passages": [], "path": [], "retrieval_ms": 0.0, "reader_ms": 0.0, "refused": True,
            "scope": {"projects": sorted(named), "versions": [], "scoped": True, "unknown_versions": bad,
                      "change_records": 0, "document_passages": 0}}


def build_service(rows: list[dict], vectors: np.ndarray, gw, *, embedder, reader, budget: int = 1000,
                  examples: list[dict] | None = None) -> Service:
    chunks = [i for i, r in enumerate(rows) if not r["pid"].startswith("chg")]
    changes = [i for i, r in enumerate(rows) if r["pid"].startswith("chg")]
    order = chunks + changes
    pool = [rows[i] for i in order]
    full = Dense(pool, np.asarray(vectors)[order].astype(np.float32), gw, embedder)
    chunk_rows = pool[: len(chunks)]
    naive = Dense(chunk_rows, full.m[: len(chunks)], gw, embedder)
    reg = vqs.registry(chunk_rows)
    from .dsge import DictIndex
    graph = vqs.Scoped("graph-dict", Bm25(pool), full, pool, reg,
                       vqs.graph_scope(DictIndex(vqs.evidence_pairs(pool)), reg, vqs.graph_sources(pool)[1]))
    svc = Service(naive, graph, gw, reader=reader, corpus={r["pid"]: r for r in pool}, examples=examples or [],
                  budget=budget, backend="vqs", guard=lambda q: refusal(q, reg))
    return svc
