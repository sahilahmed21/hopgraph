"""Compare SelfGraph `check_answerable` with the hand-written version gate on the VQS version graph.

Cases: every registry label (real), a patch/prefix variant of each label (real, covered), and perturbed versions (fake).
Usage: python scripts/answerable_agreement.py [graph.sqlite]   (loads the graph into the file on first run)
"""
import asyncio, json, os, sys, time
from collections import Counter
from selfgraph import SelfGraph, SQLiteStore
from proveit import vqs, vqs_live

D = "data_vqs"


def cases(reg):
    out = []
    for p, labels in sorted(reg.items()):
        for v in labels:
            out.append((p, v, "label"))
            if v.endswith(".x"):
                out.append((p, v[:-1] + "7.3", "series-patch"))
            elif v.count(".") == 1:
                out.append((p, v + ".0", "prefix-patch"))
            parts = v.rstrip(".x").split(".")
            if parts[0].isdigit():
                out.append((p, ".".join([str(int(parts[0]) + 900)] + parts[1:] + (["0"] if len(parts) == 1 else [])), "fake-major"))
                out.append((p, f"{parts[0]}.{int(parts[1]) + 90 if len(parts) > 1 and parts[1].isdigit() else 90}.3", "fake-minor"))
    return out


async def main(db):
    rows = [json.loads(l) for f in ("corpus", "changes") for l in open(f"{D}/{f}.jsonl", encoding="utf-8")]
    reg = vqs.registry([r for r in rows if not r["pid"].startswith("chg")])
    async with SelfGraph(store=SQLiteStore(db), llm=None) as g:
        if not os.path.exists(db + ".loaded"):
            t = time.time(); r = await vqs.load_graph(g, rows); open(db + ".loaded", "w").write("ok")
            print("loaded", r["sources"], "sources,", len(r["failed"]), "failed,", round(time.time() - t), "s")
        res, bad = Counter(), []
        for p, v, kind in cases(reg):
            q = f"What changed in {p.replace('_', ' ')} {v}?"
            hand = bool(vqs_live.unknown_versions(q, reg))          # True = refuse
            rep = await g.check_answerable(q, terms=[f"{p} {v}"])
            sg = rep.verdict == "not_answerable"                    # True = refuse
            gate = bool(await vqs_live.graph_unknown_versions(g, q, reg))  # raw check_answerable + our label matching
            res[(kind, "raw", "agree" if hand == sg else "differ")] += 1
            res[(kind, "gate", "agree" if hand == gate else "differ")] += 1
            if hand != gate and len(bad) < 12:
                bad.append((kind, q, "hand refuses" if hand else "hand answers", "gate refuses" if gate else "gate answers"))
        for k in sorted(res): print(k, res[k])
        for b in bad: print(b)

asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "answerable.sqlite"))
