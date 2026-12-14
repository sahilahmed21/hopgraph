"""Compare two versions of one document with SelfGraph's own versioning: insert.text(facts=..., replace_source=True)
returns source_diff, the relations kept, added and retired. Runs on SelfGraph's embedded SQLiteStore in a throwaway
folder, so it needs no HydraDB server, no model call and no memory that outlives the request.

Facts are built by code (one Section per heading, one Content per section body hash), never from user text in a query."""
import asyncio
import hashlib
import re
import tempfile
from pathlib import Path

MAX_BYTES = 200_000
MAX_SECTIONS = 5000
HEAD = re.compile(r"^(#{1,4})\s+(.+?)\s*(?:\[#\]\(.*)?$")


def sections(text: str) -> dict[str, str]:
    out, cur, seen = {}, None, {}
    for line in text.split("\n"):
        m = HEAD.match(line)
        if m:
            base = re.sub(r"[^a-z0-9]+", "-", m.group(2).lower()).strip("-")[:60] or "x"
            n = seen.get(base, 0)  # a repeated heading gets one more "-" each time, counted instead of probed
            seen[base] = n + 1
            cur = base + "-" * n
            if len(out) >= MAX_SECTIONS:
                raise ValueError(f"more than {MAX_SECTIONS} sections")
            out[cur] = ""
        elif cur is not None:
            out[cur] += line + "\n"
    return out


def facts_for(family: str, secs: dict[str, str]) -> dict:
    doc = "doc:" + re.sub(r"[^a-z0-9]+", "-", family.lower())
    ents, rels = [{"id": doc, "type": "doc", "name": family}], []
    for s, body in secs.items():
        sid, cid = f"sect:{doc[4:]}/{s}", "content:" + hashlib.sha1(" ".join(body.split()).encode()).hexdigest()[:12]
        ents += [{"id": sid, "type": "sect", "name": s}, {"id": cid, "type": "content", "name": cid[8:]}]
        rels += [{"from_entity": doc, "type": "HAS_SECTION", "to_entity": sid}, {"from_entity": sid, "type": "HAS_CONTENT", "to_entity": cid}]
    return {"entities": list({e["id"]: e for e in ents}.values()), "relations": rels}


def _norm(t: str) -> str:
    return " ".join(t.split())


def _check(text: str, label: str) -> None:
    if not text.strip():
        raise ValueError(f"{label} is empty")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError(f"{label} is over {MAX_BYTES} bytes")


async def compare(old: str, new: str) -> dict:
    _check(old, "old"), _check(new, "new")
    from selfgraph import SQLiteStore, SelfGraph

    a, b = sections(old), sections(new)
    with tempfile.TemporaryDirectory() as d:
        async with SelfGraph(store=SQLiteStore(str(Path(d) / "g.db")), namespace="diff") as g:
            res = None
            for text, secs, day in ((old, a, "2020-01-01"), (new, b, "2020-02-01")):
                res = await g.insert.text(text, source_id="doc", facts=facts_for("doc", secs), replace_source=True, event_time=day)
    sd = res.source_diff
    return {
        "added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()),
        "changed": sorted(k for k in a.keys() & b.keys() if _norm(a[k]) != _norm(b[k])),
        "source_diff": {"added": len(sd.added), "retired": len(sd.retired), "kept": len(sd.kept)},
        "store": "selfgraph-sqlite",
    }


def compare_sync(old: str, new: str) -> dict:
    return asyncio.run(compare(old, new))
