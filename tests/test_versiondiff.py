import pytest

from proveit.versiondiff import MAX_BYTES, compare_sync, sections

OLD = "# Title\nintro\n## A\nalpha one\n## B\nbeta one\n"
NEW = "# Title\nintro\n## B\nbeta two\n## C\ngamma\n"


def test_sections_split_on_headings_and_dedupe_names():
    s = sections("# X\na\n## Y\nb\n## Y\nc\n")
    assert list(s) == ["x", "y", "y-"]


def test_compare_lists_added_removed_changed():
    r = compare_sync(OLD, NEW)
    assert r["added"] == ["c"] and r["removed"] == ["a"] and r["changed"] == ["b"]


def test_source_diff_counts_follow_the_section_changes():
    # an added or removed section is 2 relations, a changed section is 1 new HAS_CONTENT
    sd = compare_sync(OLD, NEW)["source_diff"]
    assert sd["added"] == 2 * 1 + 1 and sd["retired"] == 2 * 1 + 1


def test_identical_documents_change_nothing():
    r = compare_sync(OLD, OLD)
    assert r["added"] == r["removed"] == r["changed"] == []
    assert r["source_diff"]["added"] == 0 and r["source_diff"]["retired"] == 0


def test_runs_on_selfgraph_embedded_store_not_a_server():
    assert compare_sync(OLD, NEW)["store"] == "selfgraph-sqlite"


def test_rejects_oversized_input():
    with pytest.raises(ValueError):
        compare_sync("x" * (MAX_BYTES + 1), NEW)


def test_rejects_empty_input():
    with pytest.raises(ValueError):
        compare_sync("   ", NEW)


def test_many_duplicate_headings_are_fast_or_refused_not_quadratic():
    import time

    t = time.time()
    with pytest.raises(ValueError):
        compare_sync("# a\n" * 20000, NEW)
    assert time.time() - t < 3
    t = time.time()
    assert len(sections("# a\n" * 4000)) == 4000
    assert time.time() - t < 3
