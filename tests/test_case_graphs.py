import json
from pathlib import Path

DATA = json.loads((Path(__file__).parent.parent / "proveit/web/case-graphs.json").read_text(encoding="utf-8"))


def test_recorded_graphs_are_self_consistent():
    assert set(DATA) == {"esjs", "peer", "gap"}
    for key, g in DATA.items():
        ids = {n["id"] for n in g["nodes"]}
        assert all(e["from"] in ids and e["to"] in ids for e in g["edges"]), key
        assert all(i in ids for i in g["path"]), key
        assert g["totals"]["shown"] == len(g["nodes"]) <= max(g["totals"]["entities"], 0) or not g["nodes"], key


def test_missing_import_graph_shows_the_retired_package():
    js = next(n for n in DATA["esjs"]["nodes"] if n["name"] == "@eslint/js")
    assert js["sides"] == ["base"] and js["resolved"]["head"] == [] and js["focus"]
    assert DATA["esjs"]["state"] == "breaks"


def test_unreadable_case_draws_no_graph():
    assert DATA["gap"]["nodes"] == [] and DATA["gap"]["state"] == "cannot_determine"
