import json
from pathlib import Path

import pytest

R = Path("proveit/web/review.json")
L = Path("proveit/web/library.json")


@pytest.mark.skipif(not R.exists(), reason="run scripts/make_review.py")
def test_review_records_resolve_and_versions_exist():
    d = json.loads(R.read_text(encoding="utf-8"))
    for name, p in d["projects"].items():
        ids = [i for v in (p.get("pairs") or p["notes"]).values() for i in v]
        assert ids and all(i in d["records"] for i in ids), name
        for k in p.get("pairs", {}):
            a, b = k.split(">")
            assert p["versions"].index(a) < p["versions"].index(b), (name, k)
    assert all(d["sources"][sid].startswith("https://huggingface.co/datasets/VersionRAG/")
               for record in d["records"].values() for sid in record["s"])


@pytest.mark.skipif(not L.exists(), reason="run scripts/make_library.py")
def test_library_has_three_arms_per_case():
    for c in json.loads(L.read_text(encoding="utf-8"))["cases"]:
        assert {"vector", "filter", "graph"} <= c.keys()
