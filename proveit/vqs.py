"""VersionQA-Software arms (bench/prereg-vqs.md): question parser, version-scoped retrieval, change records, graph load.

Reads : data_vqs/corpus.jsonl (chunks of every document version), data_vqs/changes.jsonl (change records)
Arms  : `Scoped` is one retrieval rule over a pool of rows: scope to the project and version the question names,
        rank inside the scope by BM25 + dense (reciprocal rank fusion), collapse identical text across versions,
        pack. The three scoped arms differ only in where the scope comes from and what is in the pool:
          vfilter       pool = chunks,           scope from a metadata table
          vfilter-diff  pool = chunks + changes, scope from a metadata table
          graph         pool = chunks + changes, scope read from HydraDB entities (project/document/version) and their
                        provenance (`graph-dict` reads the same rows from memory: the control)
The parser reads only the question text and the corpus's own project and version names.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Awaitable, Callable

import numpy as np

from .data_vqs import version_key
from .pack import Context, Passage, pack
from .retrievers import RRF_K, Bm25, Dense, tokenize

PROJECT_RX = {
    "docker_compose": r"docker[ -]?compose|\bcompose\b",
    "docker_engine": r"docker engine|\bdocker\b",
    "golang": r"\bgolang\b|\bgo\b|\bgo1\.\d+",
    "java_jdk": r"\bjava\b|\bjdk\b",
    "kubernetes": r"kubernetes|\bk8s\b",
    "mysql": r"mysql",
    "nodejs": r"node\.?js|\bnode\b",
    "numpy": r"numpy",
    "pandas": r"pandas",
    "postgresql": r"postgres(?:ql)?",
    "python": r"\bpython\b|cpython",
    "pytorch": r"pytorch|\btorch\b",
    "ros2": r"\bros ?2?\b",
    "scipy": r"scipy",
    "tensorflow": r"tensorflow",
    "tensorrt-llm": r"tensorrt",
    "wireshark": r"wireshark",
}
_VERSION_TOKEN = re.compile(r"(?<![\w.])((?:go|v)?\d+(?:\.\d+)*(?:rc\d+|\.x)?)(?![\w])")
_WORD_VERSIONS = ("humble", "iron", "jazzy", "kilted", "rolling")
_LISTING = re.compile(r"\b(exist|exists|latest|oldest|newest|earliest|most recent|which versions|available versions|"
                      r"list of versions|how many versions)\b", re.I)


def norm_version(v: str) -> str:
    return re.sub(r"^(?:go|v)", "", v.strip().lower())


def registry(rows: list[dict]) -> dict[str, list[str]]:
    """project -> versions, oldest to newest, from the corpus itself (chunk rows, not change rows)."""
    vs: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if not r["pid"].startswith("chg"):
            vs[r["project"]].add(r["version"])
    return {p: sorted(v, key=lambda x: (version_key(x), x)) for p, v in vs.items()}


def parse_question(q: str, reg: dict[str, list[str]]) -> tuple[set[str], set[str]]:
    """(projects, versions) the question names. Versions are normalised labels that exist for a named project."""
    ql = q.lower()
    projects = {p for p, rx in PROJECT_RX.items() if p in reg and re.search(rx, ql)}
    if "docker_compose" in projects and "docker engine" not in ql:
        projects.discard("docker_engine")
    known = {norm_version(v) for p in projects for v in reg[p]}
    toks = {norm_version(t) for t in _VERSION_TOKEN.findall(ql)} | {w for w in _WORD_VERSIONS if w in ql}
    return projects, {t for t in toks if t in known}


def is_listing(q: str) -> bool:
    return bool(_LISTING.search(q))


def eid_project(p: str) -> str:
    return f"project:{p}"


def eid_version(p: str, v: str) -> str:
    return f"version:{p}@{norm_version(v)}"


def eid_document(family: str) -> str:
    return f"document:{family}"


def registry_text(project: str, versions: list[str]) -> str:
    return (f"Versions of {project} that exist in this corpus, oldest to newest: {', '.join(versions)}. "
            f"Oldest: {versions[0]}. Newest: {versions[-1]}. A version not in this list does not exist in the corpus.")


# ---- change records -------------------------------------------------------------------------------------------

CHANGE_SYSTEM = (
    "You write change records for software documentation. You are given numbered diff hunks between two consecutive "
    "versions of one document. For each hunk write ONE sentence saying what was added, removed or changed, naming the "
    "function, parameter, option, class or concept. Use only the hunk. If a hunk is only formatting, links or "
    "whitespace, write exactly: no substantive change. Reply with a JSON list of strings, one per hunk, in order.")
HUNK_CHARS = 1200
BATCH_CHARS = 6000
BATCH_MAX = 6


def doc_texts(rows: list[dict]) -> dict[tuple[str, str], str]:
    parts: dict[tuple[str, str], list[str]] = defaultdict(list)
    for r in rows:
        parts[(r["family"], r["version"])].append(r["text"])
    return {k: "\n\n".join(v) for k, v in parts.items()}


def diff_hunks(rows: list[dict]) -> list[dict]:
    """One hunk per changed block between consecutive versions of every `docs/` family. Release-note families
    (`changelog/`) need none: each version's notes already state what is new."""
    texts = doc_texts(rows)
    proj = {r["family"]: r["project"] for r in rows}
    fam: dict[str, list[str]] = defaultdict(list)
    for f, v in texts:
        if f.startswith("docs/"):
            fam[f].append(v)
    out = []
    for f in sorted(fam):
        vs = sorted(fam[f], key=lambda x: (version_key(x), x))
        for v0, v1 in zip(vs, vs[1:]):
            a, b = texts[(f, v0)].split("\n"), texts[(f, v1)].split("\n")
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
                if tag == "equal":
                    continue
                old, new = "\n".join(a[i1:i2])[:HUNK_CHARS], "\n".join(b[j1:j2])[:HUNK_CHARS]
                if len(old) + len(new) >= 20:
                    out.append({"family": f, "project": proj[f], "v0": v0, "v1": v1,
                                "old": old, "new": new})
    return out


def batches(hunks: list[dict]) -> list[list[dict]]:
    out, cur, n = [], [], 0
    for h in hunks:
        sz = len(h["old"]) + len(h["new"])
        same = cur and (h["family"], h["v0"], h["v1"]) == (cur[0]["family"], cur[0]["v0"], cur[0]["v1"])
        if cur and (not same or n + sz > BATCH_CHARS or len(cur) >= BATCH_MAX):
            out.append(cur)
            cur, n = [], 0
        cur.append(h)
        n += sz
    if cur:
        out.append(cur)
    return out


def batch_prompt(b: list[dict]) -> str:
    head = f"Document: {b[0]['family'].split('/', 1)[1]} ({b[0]['project']}). Versions {b[0]['v0']} -> {b[0]['v1']}.\n\n"
    return head + "\n\n".join(f"Hunk {i}:\nREMOVED:\n{h['old'] or '(nothing)'}\nADDED:\n{h['new'] or '(nothing)'}"
                              for i, h in enumerate(b, 1))


def parse_reply(text: str, n: int) -> list[str] | None:
    m = re.search(r"\[.*\]", text, re.S)
    try:
        arr = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None
    return [str(x).strip() for x in arr] if isinstance(arr, list) and len(arr) == n else None


def change_rows(b: list[dict], sentences: list[str]) -> list[dict]:
    out = []
    for h, s in zip(b, sentences):
        if not s or s.lower().startswith("no substantive change"):
            continue
        name = h["family"].split("/", 1)[1]
        text = f"Change in {h['project']} {name} between version {h['v0']} and version {h['v1']}: {s}"
        pid = "chg" + hashlib.sha1(f"{h['family']}\n{h['v0']}\n{h['v1']}\n{s}".encode("utf-8")).hexdigest()[:14]
        out.append({"pid": pid, "title": f"[{h['project']} | {name} | change {h['v0']} -> {h['v1']}]", "text": text,
                    "project": h["project"], "family": h["family"], "version": h["v1"], "also": h["v0"], "key": pid})
    return out


async def write_changes(rows: list[dict], gw, reader, out: Path, concurrency: int = 4) -> dict:
    hs = batches(diff_hunks(rows))
    sem = asyncio.Semaphore(concurrency)
    res: list[list[dict] | None] = [None] * len(hs)
    bad = 0

    async def one(i: int, b: list[dict]) -> None:
        nonlocal bad
        async with sem:
            r = await gw.chat_full(reader, CHANGE_SYSTEM, batch_prompt(b), temperature=0.0)
        s = parse_reply(r["text"], len(b))
        if s is None:
            bad += 1
            s = []
        res[i] = change_rows(b, s) if s else []

    await asyncio.gather(*[one(i, b) for i, b in enumerate(hs)])
    recs = [r for x in res if x for r in x]
    out.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in recs), encoding="utf-8")
    return {"batches": len(hs), "hunks": sum(len(b) for b in hs), "unparsed_batches": bad, "records": len(recs)}


# ---- retrieval ------------------------------------------------------------------------------------------------

ScopeFn = Callable[[set, set], Awaitable["set[str] | None"]]


def meta_scope(rows: list[dict]) -> ScopeFn:
    """Scope from a metadata table: the pids of rows in the named projects and, if any version is named, in them."""
    async def scope(projects: set, versions: set) -> set[str] | None:
        if not projects:
            return None
        inp = [r["pid"] for r in rows if r["project"] in projects]
        if versions:
            vers = [r["pid"] for r in rows if r["project"] in projects
                    and (norm_version(r["version"]) in versions or norm_version(r.get("also", "")) in versions)]
            if len(vers) >= 3:
                return set(vers)
        return set(inp)
    return scope


def graph_scope(index, reg: dict[str, list[str]], expand: dict[str, list[str]], cap: int = 100000) -> ScopeFn:
    """Scope read from entities: sources whose provenance points at the version entities named, else at the project.
    A source is a change record (its own pid) or a document version (`expand` lists its chunk pids)."""
    def pids_of(got: dict) -> set[str]:
        if any(ps is None for ps in got.values()):
            raise RuntimeError("entity has more sources than the cap")
        return {p for ps in got.values() for s in ps for p in expand.get(s, [s])}

    async def scope(projects: set, versions: set) -> set[str] | None:
        if not projects:
            return None
        ve = [eid_version(p, v) for p in sorted(projects) for v in reg[p] if norm_version(v) in versions]
        if ve:
            pids = pids_of(await index.passages(ve, cap))
            if len(pids) >= 3:
                return pids
        return pids_of(await index.passages([eid_project(p) for p in sorted(projects)], cap))
    return scope


class Scoped:
    def __init__(self, name: str, bm25: Bm25, dense: Dense, rows: list[dict], reg: dict, scope: ScopeFn, *,
                 depth: int = 50, registry_fn: Callable[[str], Awaitable[list[str] | None]] | None = None):
        self.name, self.bm25, self.dense, self.rows, self.reg, self.scope, self.depth = name, bm25, dense, rows, reg, scope, depth
        self.registry_fn = registry_fn
        self.pid_ix = {r["pid"]: i for i, r in enumerate(rows)}
        self.versions_of: dict[str, list[str]] = defaultdict(list)
        for r in rows:
            if r["version"] not in self.versions_of[r["key"]]:
                self.versions_of[r["key"]].append(r["version"])

    async def prepare(self, questions: list[dict]) -> None:
        await self.dense.prepare(questions)

    async def retrieve(self, question: str, budget_tokens: int) -> Context:
        t = time.perf_counter()
        projects, versions = parse_question(question, self.reg)
        allowed = await self.scope(projects, versions)
        mask = None
        if allowed is not None:
            mask = np.zeros(len(self.rows), dtype=bool)
            mask[[self.pid_ix[p] for p in allowed if p in self.pid_ix]] = True
        qv = np.asarray((await self.dense.gw.embed(self.dense.emb, [question]))[0], dtype=np.float32)
        qv = qv / (np.linalg.norm(qv) or 1.0)
        sims = self.dense.m @ qv
        bm = self.bm25.bm25.get_scores(tokenize(question))
        fused: dict[int, float] = {}
        for sc in (bm, sims):
            s = np.where(mask, sc, -np.inf) if mask is not None else sc
            for rank, i in enumerate(np.argsort(-s, kind="stable")[: self.depth]):
                if np.isfinite(s[i]):
                    fused[int(i)] = fused.get(int(i), 0.0) + 1.0 / (RRF_K + rank + 1)
        passages, seen = [], set()
        if is_listing(question) and projects:
            for p in sorted(projects):
                vs = await self.registry_fn(p) if self.registry_fn else self.reg.get(p)
                if vs:
                    passages.append(Passage(f"registry:{p}", registry_text(p, vs), 1.0, "registry"))
        for i in sorted(fused, key=lambda i: (-fused[i], i)):
            r = self.rows[i]
            if r["key"] in seen:
                continue
            seen.add(r["key"])
            vs = self.versions_of[r["key"]]
            if r["pid"].startswith("chg"):
                text = f"{r['title']}. {r['text']}"
            else:
                head = f"[{r['project']} | {r['family'].split('/', 1)[1]} | versions {', '.join(vs)}]"
                text = f"{head}. {r['text']}"
            passages.append(Passage(r["pid"], text, fused[i], "rrf"))
        ctx = pack(passages, budget_tokens)
        ctx.latency_ms = (time.perf_counter() - t) * 1000
        ctx.trace = {"projects": sorted(projects), "versions": sorted(versions), "scoped": allowed is not None}
        return ctx


# ---- graph load -----------------------------------------------------------------------------------------------

def docver_id(family: str, version: str) -> str:
    return "dv" + hashlib.sha1(f"{family}\n{version}".encode("utf-8")).hexdigest()[:14]


def graph_sources(rows: list[dict]) -> tuple[list[tuple[str, dict]], dict[str, list[str]]]:
    """What the graph stores. One source per document version (its chunks are listed by `expand`, a structural fact
    of the corpus) and one per change set, the change records between two versions of a document, whose version
    entities are the new and the old version. HydraDB 0.5.0 scans the vertex set on every write, so per-chunk and
    per-record sources (29k, then 6k) were out of reach."""
    expand: dict[str, list[str]] = defaultdict(list)
    out: dict[str, dict] = {}
    for r in rows:
        ents = [{"id": eid_project(r["project"]), "type": "Project", "name": r["project"]},
                {"id": eid_document(r["family"]), "type": "Document", "name": r["family"]}]
        vs = [r["version"]] + ([r["also"]] if r.get("also") else [])
        ents += [{"id": eid_version(r["project"], v), "type": "Version", "name": f"{r['project']} {v}"} for v in vs]
        sid = (docver_id(r["family"], r["version"] + "\n" + r["also"]) if r["pid"].startswith("chg")
               else docver_id(r["family"], r["version"]))
        expand[sid].append(r["pid"])
        out[sid] = {"entities": ents}
    return sorted(out.items()), dict(expand)


def evidence_pairs(rows: list[dict]) -> list[tuple[str, str]]:
    """(source id, entity id) rows the load writes: the same rows the HydraDB store must return (control `graph-dict`)."""
    return [(sid, e["id"]) for sid, f in graph_sources(rows)[0] for e in f["entities"]]


async def load_graph(graph, rows: list[dict], *, concurrency: int = 8) -> dict:
    """Write the version graph (see graph_sources). Release order lives in the corpus-derived registry text, not in
    HAS_RELEASE edges: the first load wrote those at 0.3 entities/s and no arm reads them."""
    srcs, _ = graph_sources(rows)
    sem = asyncio.Semaphore(concurrency)
    failed = []

    async def one(sid: str, facts: dict) -> None:
        async with sem:
            try:
                await graph.insert.facts(facts, source_id=sid)
            except Exception as e:  # noqa: BLE001 - counted, the caller checks the totals
                failed.append((sid, f"{type(e).__name__}: {e}"[:200]))

    await asyncio.gather(*[one(sid, f) for sid, f in srcs])
    return {"sources": len(srcs), "failed": failed}


async def verify_graph(index, rows: list[dict]) -> dict:
    """Count check: every project entity must return exactly the sources the corpus says it has (a half-loaded or
    stale store fails here, not silently inside the arms)."""
    pairs = evidence_pairs(rows)
    want: dict[str, set[str]] = defaultdict(set)
    for sid, e in pairs:
        if e.startswith("project:"):
            want[e].add(sid)
    got = await index.passages(sorted(want), 10**6)
    bad = {e: (len(want[e]), len(got.get(e) or [])) for e in want if set(got.get(e) or []) != want[e]}
    return {"projects": len(want), "mismatched": bad}
