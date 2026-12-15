import asyncio
import os

import pytest

from proveit.upgrade import graph as G
from proveit.upgrade import hydra_graph as H

ROWS = [("IMPORTS", "src/App.vue", "vue", {}), ("IMPORTS", "a.js", "lodash", {}),
        ("DECLARES", "base", "vue", {}), ("DECLARES", "base", "unrelated", {}),
        ("RESOLVES_TO", "base", "vue@3.0.0-RC.1", {}), ("RESOLVES_TO", "head", "vue@3.0.0-RC.1", {}),
        ("RESOLVES_TO", "base", "unrelated@1.0.0", {}), ("PINS_RUNTIME", "22.1.0", "node", {}),
        ("PEER_REQUIRES", "plug@1.0.0", "eslint", {"range": "^9"}), ("RESOLVES_TO", "head", "plug@1.0.0", {}),
        ("PEER_POLICY", "fatal", "", {}), ("LOCK_STALE", "no", "", {})]


def test_relevant_drops_only_unqueried_packages():
    kept = H.relevant(ROWS, "eslint")
    assert ("DECLARES", "base", "unrelated", {}) not in kept and ("RESOLVES_TO", "base", "unrelated@1.0.0", {}) not in kept
    assert ("RESOLVES_TO", "head", "vue@3.0.0-RC.1", {}) in kept and ("RESOLVES_TO", "head", "plug@1.0.0", {}) in kept


def test_facts_use_type_slug_ids_and_keep_original_text_in_name():
    f = H.to_facts(H.relevant(ROWS, "eslint"))
    ents = {e["id"]: e for e in f["entities"]}
    assert all(i.split(":", 1)[0] == e["type"].lower() for i, e in ents.items())
    assert ents["file:src/App.vue"]["name"] == "src/App.vue"  # SelfGraph lowercases ids, so the name carries the truth
    assert ents["case:root"]["properties"] == {"peer_fatal": True, "lock_stale": False}


@pytest.mark.skipif(not os.environ.get("PROVEIT_UPG_HYDRA"), reason="needs a fresh HydraDB container (PROVEIT_UPG_HYDRA=bolt://...)")
def test_round_trip_through_hydradb():
    from selfgraph import HydraDBStore, SelfGraph

    async def go():
        sg = await SelfGraph(store=HydraDBStore(os.environ["PROVEIT_UPG_HYDRA"], auth=os.environ["PROVEIT_HYDRA_TOKEN"]),
                             namespace="case-unit" + os.urandom(3).hex()).__aenter__()
        return await H.build(sg, ROWS, "eslint")
    ctrl, hyd = asyncio.run(go())
    assert G.parity(ctrl, hyd, [("plug", "1.0.0")]) == [] and hyd.importers("vue") == ["src/App.vue"]
