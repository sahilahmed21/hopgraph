"""Read a bounded, editor-reviewed upgrade trace from SelfGraph on HydraDB."""
import asyncio
import hashlib
import json
from pathlib import Path

from selfgraph import HydraDBStore, SelfGraph

REVIEW_BYTES = (Path(__file__).parent / "web" / "eslint-review.json").read_bytes()
REVIEW = json.loads(REVIEW_BYTES)
REVISION = hashlib.sha256(REVIEW_BYTES).hexdigest()[:16]


def facts():
    release = {"id": "release:target", "type": "Release", "name": f"ESLint {REVIEW['to']}"}
    entities = [release]
    relations = []
    for source_id, source in REVIEW["sources"].items():
        entities.append({"id": f"document:{source_id}", "type": "Document", "name": source["label"]})
    for finding in REVIEW["findings"]:
        finding_id = f"finding:{finding['id']}"
        entities.append({"id": finding_id, "type": "Finding", "name": finding["title"]})
        relations.append({"from_entity": release["id"], "type": "HAS_REVIEW_FINDING", "to_entity": finding_id})
        relations.append({"from_entity": finding_id, "type": "CITES_TARGET_RELEASE",
                          "to_entity": f"document:{finding['citation']}"})
        for source_id in finding["sources"]:
            relations.append({"from_entity": finding_id, "type": "HAS_REVIEW_CONTEXT", "to_entity": f"document:{source_id}"})
    return {"entities": entities, "relations": relations}


class ReviewTrace:
    def __init__(self, uri, token, *, namespace=None):
        self.uri = uri
        self.token = token
        self.namespace = namespace or f"upgrade-{REVISION}"
        self._seeded = False
        self._admission = asyncio.Lock()

    async def read(self, finding_id):
        finding = next((item for item in REVIEW["findings"] if item["id"] == finding_id), None)
        if finding is None:
            raise KeyError(finding_id)
        # The endpoint has one bounded graph and can reject concurrent work while the database warms.
        if self._admission.locked():
            raise RuntimeError("upgrade graph is busy")
        async with self._admission:
            async with asyncio.timeout(8):
                async with SelfGraph(store=HydraDBStore(self.uri, auth=self.token, connection_timeout=2),
                                     namespace=self.namespace, llm=None) as graph:
                    if not self._seeded:
                        await graph.insert.text("Editor-reviewed ESLint upgrade evidence.",
                                                source_id=REVIEW["id"], facts=facts(), replace_source=True)
                        self._seeded = True
                    citation = finding["citation"]
                    path = await graph.find_path("release:target", f"document:{citation}", direction="out", max_depth=2,
                                                 types=["HAS_REVIEW_FINDING", "CITES_TARGET_RELEASE"])
        if (not path.found or [step.entity.id for step in path.steps] !=
                [f"finding:{finding_id}", f"document:{citation}"]):
            self._seeded = False
            raise RuntimeError("upgrade citation path is missing")
        return {"backend": "hydradb", "review": REVIEW["id"], "finding": finding_id, "revision": REVISION,
                "start": path.start.name, "edges": [{"type": step.relation.type, "to": step.entity.name}
                                                     for step in path.steps],
                "source": REVIEW["sources"][citation]["url"]}
