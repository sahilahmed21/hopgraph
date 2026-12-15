"""Live entry point: a public GitHub PR URL in, a verdict per bumped package out. Same pipeline as the benchmark.

Bounds: public github.com PRs only (Http allow-lists hosts), at most 300 changed files, a 25 MB tarball (the Render host has 512 MiB),
at most 3 bumped packages. Blocking I/O: call it from a worker thread."""
from __future__ import annotations

import re
import time

from . import pipeline, report, sg_diff, snapshot
from .http import Http, Permanent, Refused, Transient

PR_URL = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d{1,7})(?:/(?:files|commits))?/?(?:[?#].*)?$")
MAX_FILES, MAX_PKGS, LIVE_TARBALL = 300, 3, 25_000_000


class Rejected(Exception):
    """A request we refuse with a message the caller may show."""


def parse(url: str) -> tuple[str, int]:
    m = PR_URL.match(url.strip())
    if not m:
        raise Rejected("Paste a pull request URL like https://github.com/owner/repo/pull/123")
    return f"{m.group(1)}/{m.group(2)}", int(m.group(3))


def analyze(url: str, http: Http) -> dict:
    repo, n = parse(url)
    t0 = time.perf_counter()
    try:
        pr = http.get_json(f"https://api.github.com/repos/{repo}/pulls/{n}")
        files: list[str] = []
        for page in (1, 2, 3):
            batch = http.get_json(f"https://api.github.com/repos/{repo}/pulls/{n}/files?per_page=100&page={page}")
            files += [f["filename"] for f in batch]
            if len(batch) < 100:
                break
        if len(files) > MAX_FILES:
            raise Rejected(f"This PR changes more than {MAX_FILES} files; pick a dependency-bump PR.")
        snap = snapshot.snapshot(http, repo, pr["base"]["sha"], pr["head"]["sha"], files, LIVE_TARBALL)
    except Permanent as e:
        raise Rejected("GitHub cannot show this PR (private, deleted or wrong URL)." if e.status in (403, 404) else f"GitHub answered {e.status}.") from None
    except Refused:
        raise Rejected("The repository is too large for the live demo; the benchmark handles larger ones offline.") from None
    except Transient:
        raise Rejected("GitHub is rate-limiting or unavailable; try again shortly.") from None
    fetched = time.perf_counter()
    out = {"repo": repo, "number": n, "title": pr.get("title", ""), "bumped": [], "timing_ms": {}}
    cands = pipeline.bumped(snap)
    out["detected"] = [b["pkg"] for b in cands]
    for b in cands[:MAX_PKGS]:
        v, ver, g = pipeline.evaluate(http, snap, b["pkg"])
        out["bumped"].append({**b, "selfgraph": sg_diff.run(g.source_rows, b["pkg"]), "new_version": ver, "state": v.state, "reason": v.reason, "comment": report.render(b["pkg"], ver, v),
                              "findings": [{"rule": f.rule, "class": f.klass, "subject": f.subject, "detail": f.detail, "path": list(f.path)} for f in v.findings]})
    if not cands:
        out["note"] = "No direct dependency in this PR moves to a new major version, so there is nothing to check."
    out["timing_ms"] = {"fetch": round((fetched - t0) * 1000), "analyse": round((time.perf_counter() - fetched) * 1000)}
    out["scope"] = "Install and build breakage from facts known before CI: undeclared imports, Node engines, peer ranges, a stale lockfile. Test failures and lint-rule changes are not modelled."
    return out
