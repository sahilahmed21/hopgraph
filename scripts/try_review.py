"""make try OLD=dir NEW=dir: review what changed between two folders of markdown docs (same file names), using
SelfGraph's insert.text(facts=..., replace_source=True) on a local HydraDB. No model call. Prints, per file, the sections
added, removed and changed, and SelfGraph's source_diff counts."""
import asyncio
import os
import sys
import time
from pathlib import Path

from scripts.sg_versions import facts_for, sections


async def main(old: Path, new: Path, uri: str) -> None:
    from selfgraph import HydraDBStore, SelfGraph
    ns = f"try{int(time.time())}"  # fresh namespace: replace_source must see versions in order, never a resumed run
    async with SelfGraph(store=HydraDBStore(uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"]), namespace=ns) as g:
        for f in sorted(p for p in new.rglob("*.md")):
            rel = f.relative_to(new)
            o = old / rel
            if not o.exists():
                print(f"## {rel}: new file"); continue
            a, b = sections(o.read_text(encoding="utf-8")), sections(f.read_text(encoding="utf-8"))
            for text, secs, day in ((o.read_text(encoding="utf-8"), a, "2020-01-01"), (f.read_text(encoding="utf-8"), b, "2020-02-01")):
                res = await g.insert.text(text, source_id=f"try:{rel}", facts=facts_for(str(rel), secs), replace_source=True, event_time=day)
            norm = lambda t: " ".join(t.split())
            added, removed = sorted(b.keys() - a.keys()), sorted(a.keys() - b.keys())
            changed = sorted(k for k in a.keys() & b.keys() if norm(a[k]) != norm(b[k]))
            sd = res.source_diff
            print(f"## {rel}: {len(added)} added, {len(removed)} removed, {len(changed)} changed sections; SelfGraph source_diff: "
                  f"{len(sd.added)} relations added, {len(sd.retired)} retired, {len(sd.kept)} kept")
            for label, ks in (("added", added), ("removed", removed), ("changed", changed)):
                for k in ks[:15]:
                    print(f"  {label}: {k}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: make try OLD=dir NEW=dir")
    asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2]), os.environ.get("HYDRA_URI", "bolt://127.0.0.1:7687")))
