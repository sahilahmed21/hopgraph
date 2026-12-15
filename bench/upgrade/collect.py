"""Collect upgrade-PR cases for one package bump: PR facts, the changed files, and CI results at base and head.

Usage: python -m bench.upgrade.collect <package> <major> <out_dir> [--max N]

Offline research tool. It reads GitHub only and stores raw JSON under out_dir/cases/<case_id>/. Failing-job log excerpts are
fetched with the gh CLI (the logs endpoint redirects to a host the service client does not allow) and are stored raw; the
label step reads them, the prediction step never does.
Sampling rule (frozen in protocol.json): Renovate-authored PRs whose title is exactly "Update dependency <pkg> to v<major>" (a minor or patch title does not match),
one per repository (the lowest PR number), ordered by (repo, number). The dev/test split is sha256(repo): first byte < 77 is dev."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from proveit.upgrade.http import Http, Permanent, Transient

BOTS = {"renovate[bot]", "renovate-bot", "app/renovate"}
NOISE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LOG_LINES = 400  # failure excerpt kept per job


def split_of(repo: str) -> str:
    return "dev" if hashlib.sha256(repo.encode()).digest()[0] < 77 else "test"


def case_id(repo: str, number: int) -> str:
    return hashlib.sha256(f"{repo}#{number}".encode()).hexdigest()[:12]


def title_ok(title: str, pkg: str, major: int) -> bool:
    return re.fullmatch(rf"(?:\w+(?:\([^)]*\))?: )?[Uu]pdate (?:dev[Dd]ependency|dependency) {re.escape(pkg)} to v{major}",
                        title.strip()) is not None


def search(http: Http, pkg: str, major: int, pages: int = 10, since: str = "2026-01-01") -> list[dict]:
    out: dict[str, dict] = {}
    for state in ("is:open", "is:closed -is:merged", "is:merged"):  # best-match order puts the exact titles first
        q = quote(f'"update dependency {pkg} to v{major}" in:title is:pr {state} created:>={since}')
        for page in range(1, pages + 1):
            try:
                d = http.get_json(f"https://api.github.com/search/issues?q={q}&per_page=100&page={page}")
            except Permanent:
                break
            for it in d.get("items", []):
                repo = it["repository_url"].split("/repos/")[1]
                if it["user"]["login"] in BOTS and title_ok(it["title"], pkg, major):
                    if repo not in out or it["number"] < out[repo]["number"]:
                        out[repo] = {"repo": repo, "number": it["number"], "title": it["title"]}
            if len(d.get("items", [])) < 100:
                break
    return [out[r] for r in sorted(out)]


def checks(http: Http, repo: str, sha: str) -> list[dict]:
    d = http.get_json(f"https://api.github.com/repos/{repo}/commits/{sha}/check-runs?per_page=100")
    return [{"id": c["id"], "name": c["name"], "status": c["status"], "conclusion": c["conclusion"],
             "app": (c.get("app") or {}).get("slug")} for c in d.get("check_runs", [])]


def job_log(repo: str, job_id: int) -> str:
    r = subprocess.run(["gh", "run", "view", "--job", str(job_id), "-R", repo, "--log-failed"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    lines = [NOISE.sub("", ln) for ln in r.stdout.splitlines()]
    return "\n".join(lines[-LOG_LINES:])


def collect_case(http: Http, item: dict, out: Path, with_logs: bool = True) -> dict:
    repo, n = item["repo"], item["number"]
    cid = case_id(repo, n)
    d = out / "cases" / cid
    if (d / "case.json").exists():
        return json.loads((d / "case.json").read_text(encoding="utf-8"))
    d.mkdir(parents=True, exist_ok=True)
    try:
        pr = http.get_json(f"https://api.github.com/repos/{repo}/pulls/{n}")
        files = http.get_json(f"https://api.github.com/repos/{repo}/pulls/{n}/files?per_page=100")
        head, base = pr["head"]["sha"], pr["base"]["sha"]
        case = {"id": cid, "repo": repo, "number": n, "title": item["title"], "split": split_of(repo), "state": pr["state"],
                "merged": pr.get("merged", False), "created_at": pr["created_at"], "head_sha": head, "base_sha": base,
                "files": [f["filename"] for f in files], "head_checks": checks(http, repo, head), "base_checks": checks(http, repo, base)}
    except (Permanent, Transient) as e:
        case = {"id": cid, "repo": repo, "number": n, "split": split_of(repo), "error": f"{type(e).__name__}: {e}"[:200]}
    if with_logs and "error" not in case:
        logs = {}
        for c in case["head_checks"]:
            if c["conclusion"] == "failure" and c["app"] == "github-actions" and len(logs) < 4:
                logs[str(c["id"])] = job_log(repo, c["id"])
        if logs:
            (d / "logs.json").write_text(json.dumps(logs), encoding="utf-8")
    (d / "case.json").write_text(json.dumps(case, indent=1), encoding="utf-8")
    return case


def main(argv: list[str]) -> int:
    pkg, major, out = argv[0], int(argv[1]), Path(argv[2])
    mx = int(argv[argv.index("--max") + 1]) if "--max" in argv else 10_000
    http = Http(out / "http-cache")
    items = search(http, pkg, major)
    if "--exclude" in argv:  # fresh round: skip every repo already collected in an earlier run (never tuned on, never scored)
        old = Path(argv[argv.index("--exclude") + 1]) / "cases"
        seen = {json.loads(f.read_text(encoding="utf-8"))["repo"] for f in old.glob("*/case.json")}
        items = [it for it in items if it["repo"] not in seen]
    (out / "candidates.json").write_text(json.dumps(items, indent=1), encoding="utf-8")
    print("candidates", len(items), file=sys.stderr)
    for i, it in enumerate(items[:mx]):
        c = collect_case(http, it, out)
        if i % 10 == 0:
            print(i, c["repo"], c.get("error", ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
