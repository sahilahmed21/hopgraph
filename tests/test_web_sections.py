"""The page compares two pasted versions in the browser when the live server is asleep. That code must split sections and
find added, removed and changed ones exactly as proveit/versiondiff.py does, so a visitor sees the same list either way."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from proveit.versiondiff import compare_sync

APP = Path("proveit/web/app.js").read_text(encoding="utf-8")
SAMPLES = [
    ("# T\nintro\n## A\nalpha one\n## B\nbeta one\n", "# T\nintro\n## B\nbeta two\n## C\ngamma\n"),
    ("# X\na\n## Y\nb\n## Y\nc\n", "# X\na\n## Y\nb\n## Y\nd\n"),
    ("## A [#](x)\nfoo\n", "## A\nfoo bar\n"),
    ("## constructor\na\n## toString\nb\n", "## constructor\nc\n## valueOf\nd\n"),
]


def run_in_browser_code(old, new):
    m = re.search(r"// BEGIN compare\n(.*?)// END compare", APP, re.S)
    assert m, "compare block markers missing in app.js"
    script = m.group(1) + f"\nconsole.log(JSON.stringify(diffVersions({json.dumps(old)}, {json.dumps(new)})));"
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("old,new", SAMPLES)
def test_browser_diff_matches_the_python_diff(old, new):
    js, py = run_in_browser_code(old, new), compare_sync(old, new)
    assert (js["added"], js["removed"], js["changed"]) == (py["added"], py["removed"], py["changed"])
