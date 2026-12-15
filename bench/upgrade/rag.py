"""RAG control arms: the fair retrieval baseline the rubric asks for. They never import proveit.upgrade.rules or graph.rows.

Corpus per case (the same text the detector's extractors read, plus the same registry metadata, but as text):
  base-commit files (package.json, lockfiles, workflows, .npmrc/.nvmrc, eslint configs, JS/TS source), the PR's own diff for
  package.json/lockfiles, the ESLint migration guide, and one registry line per declared dependency (peerDependencies, engines of
  the highest version its declared range allows).
Query is one fixed string. Chunks 1500 chars / 150 overlap, top K=12. No tuning on test: k, chunk size, query and the dense
shortlist (BM25 top 60) were fixed before any case was run.
  rag_bm25  : BM25 over chunks.
  rag_dense : BM25 top-60 shortlist re-ranked by text-embedding-3-small cosine.
Every LLM call records tokens and wall time so cost and latency per case are measured, not estimated."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from bench.upgrade.baselines import PRICE_IN, PRICE_OUT, SCHEMA, SYSTEM
from proveit.upgrade import facts, registry, semver
from proveit.upgrade.http import Http, Permanent, Refused, Transient
from proveit.upgrade.snapshot import LOCKS, MAX_SRC_BYTES, SKIP_DIRS

CHUNK, OVERLAP, TOPK, SHORTLIST, REPO_CHARS = 1500, 150, 12, 60, 4_000_000
PRICE_EMB = 0.1  # USD per million tokens, above the deployment's list price, like the chat prices
QUERY = ("Will upgrading {pkg} to its new major version make CI fail for this repository? peerDependencies engines node version "
         "missing module undeclared import eslint config plugin lockfile install")
_TOK = re.compile(r"[A-Za-z0-9_@./-]+")


def tok(s: str) -> list[str]:
    return [t.lower() for t in _TOK.findall(s)]


def chunks(path: str, text: str) -> list[str]:
    step = CHUNK - OVERLAP
    return [f"[{path}]\n{text[i:i + CHUNK]}" for i in range(0, max(len(text), 1), step)]


def _priority(path: str) -> int:
    b = path.rsplit("/", 1)[-1]
    if b == "package.json" or path.startswith(".github/workflows/") or b in (".npmrc", ".nvmrc", ".node-version", ".tool-versions"):
        return 0
    if "eslint" in b:
        return 1
    if b in LOCKS:
        return 2
    return 3


def repo_files(tarball: bytes) -> list[tuple[str, str]]:
    out = []
    with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as tf:
        for m in tf:
            if not m.isfile() or m.size > 8_000_000:
                continue
            path = m.name.split("/", 1)[1] if "/" in m.name else m.name
            if any(d in path for d in SKIP_DIRS):
                continue
            b = path.rsplit("/", 1)[-1]
            keep = (b == "package.json" or b in LOCKS or b in (".nvmrc", ".node-version", ".tool-versions", ".npmrc")
                    or (path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")))
                    or "eslint" in b.lower() or (path.endswith(facts.SRC_EXT) and m.size <= MAX_SRC_BYTES))
            if keep:
                out.append((path, tf.extractfile(m).read().decode("utf-8", "replace")))
    out.sort(key=lambda f: (_priority(f[0]), f[0]))
    return out


def pr_patches(http: Http, repo: str, number: int) -> list[tuple[str, str]]:
    try:
        files = http.get_json(f"https://api.github.com/repos/{repo}/pulls/{number}/files?per_page=100")
    except (Permanent, Refused, Transient):
        return []
    return [(f"PR diff {f['filename']}", f.get("patch", "")[:30_000]) for f in files
            if f["filename"].rsplit("/", 1)[-1] == "package.json" or f["filename"].rsplit("/", 1)[-1] in LOCKS]


def registry_lines(http: Http, snap: dict) -> list[tuple[str, str]]:
    mans = snap["head"]["manifests"] or snap["base"]["manifests"]
    declared = {}
    for m in mans:
        for k in ("deps", "dev"):
            declared.update(m[k])
    lines = []
    for name, rng in sorted(declared.items())[:150]:
        pk = registry.packument(http, name)
        ok = [v for v in pk if "-" not in v and _sat(v, rng)]
        if not ok:
            continue
        v = max(ok, key=semver.parse)
        e = pk[v]
        lines.append(f"{name}@{v} (highest satisfying declared range {rng}): peerDependencies={json.dumps(e['peer'])} engines={json.dumps(e['engines'])}")
    return [("registry metadata", "\n".join(lines))]


def _sat(v: str, rng: str) -> bool:
    try:
        return semver.satisfies(v, rng)
    except Exception:  # noqa: BLE001  malformed range in user-authored manifest: treat as not satisfying
        return False


def build_corpus(http: Http, case: dict, snap: dict, notes: str, store: Path) -> list[str]:
    f = store / f"{case['id']}.json.gz"
    if f.exists():
        return json.loads(gzip.decompress(f.read_bytes()))
    tarball = http.get_bytes(f"https://codeload.github.com/{case['repo']}/tar.gz/{case['base_sha']}", accept="application/x-gzip",
                             max_bytes=60_000_000, cache=False)
    docs = pr_patches(http, case["repo"], case["number"]) + registry_lines(http, snap) + [("migration-guide.md", notes)] + repo_files(tarball)
    out, used = [], 0
    for path, text in docs:
        if used >= REPO_CHARS:
            break
        used += len(text)
        out += chunks(path, text)
    f.write_bytes(gzip.compress(json.dumps(out).encode("utf-8")))
    return out


class Arm:
    def __init__(self, provider, embedder, cache: Path, cap_usd: float):
        self.p, self.e, self.cache, self.cap = provider, embedder, cache, cap_usd
        self.usd, self.lock = 0.0, threading.Lock()
        cache.mkdir(parents=True, exist_ok=True)

    def _spend(self, usd: float) -> None:
        with self.lock:
            self.usd += usd

    def _embed(self, texts: list[str]) -> tuple[np.ndarray, int]:
        out, miss, tokens = [None] * len(texts), [], 0
        for i, t in enumerate(texts):
            f = self.cache / ("e" + hashlib.sha256(t.encode()).hexdigest() + ".npy")
            if f.exists():
                out[i] = np.load(f)
            else:
                miss.append(i)
        for s in range(0, len(miss), 64):
            ix = miss[s:s + 64]
            r = self.e.embed([texts[i] for i in ix])
            tokens += r["in_tok"]
            for i, v in zip(ix, r["vectors"]):
                a = np.asarray(v, dtype=np.float32)
                np.save(self.cache / ("e" + hashlib.sha256(texts[i].encode()).hexdigest() + ".npy"), a)
                out[i] = a
        self._spend(tokens * PRICE_EMB / 1e6)
        return np.vstack(out), tokens

    def retrieve(self, corpus: list[str], pkg: str, dense: bool) -> tuple[list[str], dict]:
        t0 = time.perf_counter()
        q = QUERY.format(pkg=pkg)
        scores = BM25Okapi([tok(c) for c in corpus]).get_scores(tok(q))
        short = list(np.argsort(-scores, kind="stable")[:SHORTLIST if dense else TOPK])
        meter = {"embed_tokens": 0}
        if dense:
            qv, t1 = self._embed([q])
            cv, t2 = self._embed([corpus[i] for i in short])
            meter["embed_tokens"] = t1 + t2
            sims = (cv / np.maximum(np.linalg.norm(cv, axis=1, keepdims=True), 1e-9)) @ (qv[0] / max(np.linalg.norm(qv[0]), 1e-9))
            short = [short[i] for i in np.argsort(-sims, kind="stable")[:TOPK]]
        meter["retrieve_ms"] = round((time.perf_counter() - t0) * 1000)
        return [corpus[i] for i in short], meter

    def decide(self, case: dict, excerpts: list[str], pkg: str, meter: dict) -> dict:
        user = f"PR TITLE\n{case['title']}\n\nRETRIEVED EXCERPTS (repository files, PR diff, registry metadata, migration guide)\n" + "\n\n".join(excerpts)
        key = hashlib.sha256((SYSTEM + user + self.p.model).encode()).hexdigest()
        f = self.cache / f"{key}.json"
        if f.exists():
            rec = json.loads(f.read_text(encoding="utf-8"))
        else:
            if self.usd >= self.cap:
                return {"state": "cannot_determine", "reason": "spend cap reached", "findings": [], "meter": meter}
            t0 = time.perf_counter()
            r = self.p.chat(SYSTEM, user, SCHEMA, None)
            ms = round((time.perf_counter() - t0) * 1000)
            self._spend(r["in_tok"] * PRICE_IN / 1e6 + r["out_tok"] * PRICE_OUT / 1e6)
            rec = {"d": json.loads(r["text"]), "in_tok": r["in_tok"], "out_tok": r["out_tok"], "llm_ms": ms}
            f.write_text(json.dumps(rec), encoding="utf-8")
        d = rec["d"]
        meter = {**meter, "in_tok": rec["in_tok"], "out_tok": rec["out_tok"], "llm_ms": rec["llm_ms"],
                 "usd": round(rec["in_tok"] * PRICE_IN / 1e6 + rec["out_tok"] * PRICE_OUT / 1e6 + meter["embed_tokens"] * PRICE_EMB / 1e6, 5)}
        return {"state": "breaks" if d["breaks"] else "no_finding", "reason": d["why"][:300], "meter": meter,
                "findings": [{"rule": "LLM", "klass": d["klass"], "subject": pkg, "detail": d["why"][:300], "path": []}] if d["breaks"] else []}


def main(pkg: str, data: str, notes_path: str, split: str, cap: float) -> None:
    from bench.upgrade.label import label_dir
    from proveit.gateway import make_provider
    root = Path(data)
    notes = Path(notes_path).read_text(encoding="utf-8")
    gh = Http(cache_dir=root / "http-cache", token=os.environ.get("GITHUB_TOKEN"))
    arm = Arm(make_provider(os.environ.get("PROVEIT_READER", "azure:gpt-5.4-mini-assistant-dev")),
              make_provider("azure:text-embedding-3-small"), root / "rag-cache", cap)
    gold = {i for i, v in label_dir(root / "cases").items() if v["gold"]}
    cases = []
    for d in sorted((root / "cases").iterdir()):
        if (d / "case.json").exists():
            c = json.loads((d / "case.json").read_text(encoding="utf-8"))
            if split in ("all", c["split"]) and c["id"] in gold and (root / "snapshots" / f"{c['id']}.json").exists():
                cases.append(c)
    cases = cases[:int(os.environ.get("LIMIT", "100000"))]
    store = root / "rag-corpus"
    store.mkdir(exist_ok=True)
    out = {"rag_bm25": {}, "rag_dense": {}}

    def one(c):
        snap = json.loads((root / "snapshots" / f"{c['id']}.json").read_text(encoding="utf-8"))
        corpus = build_corpus(gh, c, snap, notes, store)
        for name, dense in (("rag_bm25", False), ("rag_dense", True)):
            ex, m = arm.retrieve(corpus, pkg, dense)
            out[name][c["id"]] = {"repo": c["repo"], **arm.decide(c, ex, pkg, m)}
        print(c["repo"], len(corpus), round(arm.usd, 3), flush=True)

    with ThreadPoolExecutor(int(os.environ.get("WORKERS", "4"))) as ex:
        list(ex.map(one, cases))
    for name, preds in out.items():
        (root / f"predictions-{name}-{split}.json").write_text(json.dumps(preds, indent=1, sort_keys=True), encoding="utf-8")
    print("spend_usd_metered", round(arm.usd, 3))


if __name__ == "__main__":
    import sys
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]))
