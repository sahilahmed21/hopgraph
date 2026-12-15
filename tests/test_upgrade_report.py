from proveit.upgrade.report import render
from proveit.upgrade.rules import Finding, Verdict


def test_render_states():
    f = Finding("R1", "MISSING_MODULE", "@eslint/js", "1 file(s) import @eslint/js", ("file:a.js", "IMPORTS", "package:@eslint/js"))
    out = render("eslint", "10.1.0", Verdict("breaks", (f,)))
    assert "R1" in out and "file:a.js -> IMPORTS -> package:@eslint/js" in out and "Declare the package" in out
    assert "Cannot determine: no lock" in render("eslint", None, Verdict("cannot_determine", reason="no lock"))
    assert "not a guarantee" in render("eslint", None, Verdict("no_finding"))
