import pytest

from proveit.upgrade import analyze, pipeline


def test_parse_accepts_only_github_pr_urls():
    assert analyze.parse("https://github.com/o/r/pull/12") == ("o/r", 12)
    assert analyze.parse("https://github.com/o/r/pull/12/files#x")[1] == 12
    for bad in ("http://github.com/o/r/pull/1", "https://evil.com/o/r/pull/1", "https://github.com/o/r/issues/1", "file:///etc/passwd", ""):
        with pytest.raises(analyze.Rejected):
            analyze.parse(bad)


def test_bumped_detects_major_changes_only():
    m = lambda p, d: {"path": p, "deps": d, "dev": {}, "peer": {}, "optional": {}}
    snap = {"base": {"manifests": [m("package.json", {"a": "^1.2.0", "b": "^2.0.0", "c": "1.0.0"})]},
            "head": {"manifests": [m("package.json", {"a": "^2.0.0", "b": "^2.1.0", "c": "1.0.0", "d": "^1.0.0"})]}}
    assert [b["pkg"] for b in pipeline.bumped(snap)] == ["a"]


def test_bumped_detects_catalog_bumps_through_the_lockfile():
    man = {"path": "package.json", "deps": {}, "dev": {"eslint": "catalog:", "lodash": "^4"}, "peer": {}, "optional": {}}
    lk = lambda e: {"package-lock.json": {"kind": "npm", "resolved": {"eslint": [e], "lodash": ["4.1.0"], "transitive": ["9.0.0"]}}}
    snap = {"base": {"manifests": [man], "locks": lk("9.0.0")}, "head": {"manifests": [man], "locks": lk("10.1.0")}}
    assert [(b["pkg"], b["from"], b["to"]) for b in pipeline.bumped(snap)] == [("eslint", "9.0.0", "10.1.0")]
