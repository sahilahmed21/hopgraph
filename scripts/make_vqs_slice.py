"""Cut the live-Q&A slice: chunks and change records of some projects, their cached embeddings (float16), and a few
demo questions taken from the DEV split only (never test). No model call: embeddings come from the replay cache.

    PYTHONPATH=. PROVEIT_PRICES=... python scripts/make_vqs_slice.py --out site/vqs-slice.npz
Reads : data_vqs/{corpus,changes,questions}.jsonl, cache/ (embeddings of `title. text` from text-embedding-3-small)
Writes: <out> (.npz with rows, vectors, examples; see proveit/vqs_live.py)
"""
import argparse
import asyncio
import json
import os
from pathlib import Path

import numpy as np

from proveit import vqs_live
from proveit.gateway import Gateway, Ledger, make_provider
from proveit.ingest import load_jsonl
from proveit.retrievers import Dense

DEFAULT = ["nodejs", "golang", "kubernetes", "pytorch", "ros2", "tensorrt-llm"]


async def main(a) -> None:
    keep = set(a.projects)
    chunks = [r for r in load_jsonl(a.data / "corpus.jsonl") if r["project"] in keep]
    changes = [r for r in load_jsonl(a.data / "changes.jsonl") if r["project"] in keep]
    pool = chunks + changes
    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    gw = Gateway(cache_dir=a.cache, ledger=Ledger(a.ledger), run_id="slice", mode="replay")
    dn = await Dense.build(pool, gw, make_provider(a.embedder, prices))
    vec = dn.m.astype(np.float16)
    qs = [q for q in load_jsonl(a.data / "questions.jsonl") if q.get("split") == "dev"
          and any(p.replace("-", "").lower() in q["question"].lower().replace("-", "").replace(".", "")
                  for p in keep)]
    by_type: dict[str, list[dict]] = {}
    for q in sorted(qs, key=lambda q: q["id"]):
        by_type.setdefault(q["type"], []).append(q)
    ex = [{"id": q["id"], "question": q["question"], "answer": q["answer"], "hops": 1, "type": t}
          for t, v in sorted(by_type.items()) for q in v[:2]]
    vqs_live.save_slice(a.out, pool, vec, ex)
    print(f"{len(chunks)} chunks + {len(changes)} change records, {vec.nbytes / 1e6:.1f} MB vectors, {len(ex)} examples")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data_vqs"))
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--ledger", default="site/slice-ledger.sqlite")
    ap.add_argument("--embedder", default="azure:text-embedding-3-small")
    ap.add_argument("--projects", nargs="+", default=DEFAULT)
    ap.add_argument("--out", type=Path, default=Path("site/vqs-slice.npz"))
    asyncio.run(main(ap.parse_args()))
