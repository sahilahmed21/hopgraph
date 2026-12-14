import asyncio

import numpy as np

from proveit import vqs_live
from proveit.dsge import DictIndex


class Boom:
    async def passages(self, eids, cap):
        raise RuntimeError("down")


def test_reads_are_recorded_and_hydra_failure_falls_back_to_memory():
    mem = DictIndex([("s1", "project:node"), ("s2", "project:node")])
    sw = vqs_live.SwitchIndex(mem)

    async def run():
        reads: list = []
        tok = vqs_live._READS.set(reads)
        try:
            await sw.passages(["project:node"], 100)
            sw.use_hydra(Boom())
            got = await sw.passages(["project:node"], 100)
        finally:
            vqs_live._READS.reset(tok)
        return reads, got

    reads, got = asyncio.run(run())
    assert [r["store"] for r in reads] == ["memory", "memory (HydraDB read failed)"]
    assert reads[0]["sources"] == 2 and sorted(got["project:node"]) == ["s1", "s2"]
