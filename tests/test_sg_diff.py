from proveit.upgrade import sg_diff

ROWS = [
    ("IMPORTS", "tooling/eslint/base.js", "@eslint/js", {}),
    ("DECLARES", "base", "eslint", {}), ("DECLARES", "head", "eslint", {}),
    ("RESOLVES_TO", "base", "eslint@9.39.5", {}), ("RESOLVES_TO", "head", "eslint@10.17.0", {}),
    ("RESOLVES_TO", "base", "@eslint/js@9.39.5", {}),  # ESLint 9 installed it; ESLint 10 does not
]


def test_selfgraph_diff_retires_the_dropped_import():
    d = sg_diff.run(ROWS, "eslint")
    assert d["store"] == "selfgraph-sqlite"
    assert d["retired"] == ["@eslint/js@9.39.5"]  # eslint 9 -> 10 is a replacement, not a loss
    assert d["added"] == ["eslint@10.17.0"]
    assert d["confirms"] == ["@eslint/js"]


def test_selfgraph_diff_is_quiet_when_nothing_is_lost():
    rows = [r for r in ROWS if r[2] != "@eslint/js@9.39.5"]
    assert sg_diff.run(rows, "eslint")["retired"] == []
