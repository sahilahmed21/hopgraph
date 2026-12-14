"""Spike: store document versions with SelfGraph's own versioning (insert.text(facts=..., replace_source=True)) and read
back source_diff, with no model call. Facts are built by code: one Section per heading, one Content per section body hash.
Versions are inserted strictly in order; event_time is a synthetic ordinal date (the corpus has no release dates)."""
import asyncio
import hashlib
import json
import os
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from proveit import vqs
from proveit.ingest import load_jsonl

HEAD = re.compile(r"^(#{1,4})\s+(.+?)\s*(?:\[#\]\(.*)?$")


def sections(text: str) -> dict[str, str]:
    out, cur = {}, None
    for line in text.split("\n"):
        m = HEAD.match(line)
        if m:
            cur = re.sub(r"[^a-z0-9]+", "-", m.group(2).lower()).strip("-")[:60] or "x"
            while cur in out:
                cur += "-"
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


async def main(project: str, uri: str, ns: str, limit: int) -> None:
    from selfgraph import HydraDBStore, SelfGraph
    allrows = [r for r in load_jsonl(Path("data_vqs/corpus.jsonl")) if r["project"] == project and not r["pid"].startswith("chg")]
    reg = vqs.registry(allrows)[project][:limit]
    report, t0 = [], time.time()
    async with SelfGraph(store=HydraDBStore(uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"]), namespace=ns) as g:
        for fam in sorted({r["family"] for r in allrows}):
            prev = None
            for i, v in enumerate(reg):
                text = "\n".join(r["text"] for r in allrows if r["family"] == fam and r["version"] == v)
                if not text:
                    continue
                secs = sections(text)
                res = await g.insert.text(text, source_id=f"sgv:{fam}", facts=facts_for(fam, secs), replace_source=True,
                                          event_time=(date(2020, 1, 1) + timedelta(days=30 * i)).isoformat())
                sd, row = res.source_diff, {"family": fam, "version": v, "sections": len(secs)}
                row["sg"] = {k: len(getattr(sd, k)) for k in ("kept", "added", "retired")}
                if prev is not None:  # each added or removed section is 2 relations, a changed section 1 new HAS_CONTENT
                    ad, rm = len(secs.keys() - prev.keys()), len(prev.keys() - secs.keys())
                    ch = sum(1 for k in secs.keys() & prev.keys() if " ".join(secs[k].split()) != " ".join(prev[k].split()))
                    row["code"] = {"added": 2 * ad + ch, "retired": 2 * rm + ch}
                    row["agree"] = row["code"]["added"] == row["sg"]["added"] and row["code"]["retired"] == row["sg"]["retired"]
                report.append(row)
                prev = secs
        d = await g.diff("2000-01-01")
        graph_diff = {"relations_added": len(d.relations_added), "relations_retired": len(d.relations_retired)}
    cmp = [r for r in report if "agree" in r]
    out = {"project": project, "namespace": ns, "inserts": len(report), "compared": len(cmp), "agree": sum(r["agree"] for r in cmp),
           "graph_diff": graph_diff, "seconds": round(time.time() - t0, 1), "event_time": "synthetic ordinal dates, 30 days apart", "report": report}
    Path("results/sgv-spike.json").write_text(json.dumps(out, indent=1))
    print({k: v for k, v in out.items() if k != "report"})


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], os.environ.get("HYDRA_URI", "bolt://127.0.0.1:7694"), sys.argv[2], int(sys.argv[3])))
