from proveit import depscan

NOTES = """# NumPy 2.5.0 Release Notes

Source: https://numpy.org/doc/stable/release/2.5.0-notes.html
Version: 2.5.0

## Expired deprecations

* `np.tostring` has been removed, use `tobytes` instead.
* Passing a bare string as dtype is not allowed any more.

## New features

* Nothing here is deprecated-looking but `foo` is now faster for large arrays.
* Added a new `bar` function for sorting.

## Notes

Python 3.9 is no longer supported by this release.
"""


def test_scan_reads_headings_and_keywords():
    found = {f["s"]: f["k"] for f in depscan.scan(NOTES)}
    assert found["np.tostring has been removed, use tobytes instead."] == "removed"
    assert found["Passing a bare string as dtype is not allowed any more."] == "deprecated"  # bullet under a heading
    assert found["Python 3.9 is no longer supported by this release."] == "removed"
    assert not any("Added a new" in s for s in found)


def test_wrapped_lines_are_joined():
    wrapped = "* The keyword argument in numpy.save\n  is deprecated. Since then\n  it warns."
    assert [f["s"] for f in depscan.scan(wrapped)] == ["The keyword argument in numpy.save is deprecated."]


def test_build_groups_by_project_and_version_and_reads_the_source():
    rows = [{"family": "changelog/numpy_releases", "pid": "a", "project": "numpy", "version": "2.5.0", "text": NOTES},
            {"family": "docs/os", "pid": "b", "project": "python", "version": "3.9", "text": "removed things here, long enough"}]
    got = depscan.build(rows)
    assert list(got) == ["numpy"]  # docs families are not release notes
    assert got["numpy"]["2.5.0"]["u"] == "https://numpy.org/doc/stable/release/2.5.0-notes.html"


def test_cap_and_length():
    big = "\n".join(f"* item {i} was removed from the public interface entirely " + "x" * 400 for i in range(40))
    rows = [{"family": "changelog/z", "pid": "a", "project": "z", "version": "1", "text": big}]
    found = depscan.build(rows)["z"]["1"]["x"]
    assert len(found) == depscan.MAX_PER_VERSION and all(len(f["s"]) <= depscan.MAX_CHARS for f in found)
