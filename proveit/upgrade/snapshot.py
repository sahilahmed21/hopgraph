"""Snapshotter: the only module that reads a repository. It turns (repo, base_sha, head_sha) into a Snapshot of facts.

Reads only: the base commit's tarball (one request, size-capped, never executed or installed), and for the head commit only
the files the PR changed. It never reads check-runs, statuses or logs, which is what keeps a prediction blind to the outcome.
The Snapshot holds extracted facts, not file text, so it is small and deterministic: the same inputs give the same JSON."""
from __future__ import annotations

import io
import json
import re
import tarfile
from urllib.parse import quote

from . import facts
from .http import Http, Permanent, Refused, Transient

TARBALL_MAX = 60_000_000
SKIP_DIRS = ("node_modules/", ".git/", "dist/", "build/", ".next/", "vendor/", "coverage/", ".yarn/", ".pnpm-store/")
MAX_SRC_BYTES = 300_000
MAX_SRC_FILES = 4000
CI_PEER_FLAG_SCRIPT = facts.CI_PEER_FLAG
LOCKS = ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock")


def _skip(path: str) -> bool:
    return any(d in path for d in SKIP_DIRS)


def read_base(tarball: bytes) -> dict:
    """Facts from a repository tarball: manifests, root lockfiles, pins and bare imports of JS/TS source."""
    manifests, locks, imports, pinfiles, scanned, npmrc = [], {}, [], {}, 0, {}
    workflows: dict[str, str] = {}
    truncated = False
    with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as tf:
        for m in tf:
            if not m.isfile() or m.size > 8_000_000:
                continue
            path = m.name.split("/", 1)[1] if "/" in m.name else m.name
            if _skip(path):
                continue
            base = path.rsplit("/", 1)[-1]
            want = (base == "package.json" or base in LOCKS or base in (".nvmrc", ".node-version", ".tool-versions", ".npmrc")
                    or (path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")))
                    or (path.endswith(facts.SRC_EXT) and m.size <= MAX_SRC_BYTES))
            if not want:
                continue
            if path.endswith(facts.SRC_EXT):
                if scanned >= MAX_SRC_FILES:
                    truncated = True
                    continue
                scanned += 1
            text = tf.extractfile(m).read().decode("utf-8", "replace")
            if base == "package.json":
                mf = facts.manifest(path, text)
                if mf:
                    manifests.append(mf)
            elif base in LOCKS:
                lk = facts.lock(path, text)
                if lk:
                    locks[path] = lk
            elif path.endswith(facts.SRC_EXT):
                imports += facts.imports(path, text)
            elif base == ".npmrc":
                if "/" not in path:
                    npmrc = facts.npmrc(text)
            else:
                pinfiles[path] = text
                workflows[path] = text
    manifests.sort(key=lambda m: m["path"])
    for m in manifests:
        if m["engines"].get("node"):
            pinfiles.setdefault(f"{m['path']}#engines", "")
    return {"manifests": manifests, "locks": locks, "imports": sorted(imports), "pins": facts.pins(pinfiles),
            "engines_node": {m["path"]: m["engines"]["node"] for m in manifests if m["engines"].get("node")},
            "schema": 2, "npmrc": npmrc, "ci_frozen": facts.ci_frozen(workflows) or any(facts.CI_FROZEN.search(json.dumps(m.get("scripts", {}))) for m in manifests), "ci_peer_flag": facts.ci_flags(workflows) or any(CI_PEER_FLAG_SCRIPT.search(json.dumps(m.get("scripts", {}))) for m in manifests), "files_scanned": scanned, "truncated": truncated}


def read_head(http: Http, repo: str, sha: str, changed: list[str]) -> dict:
    """Facts from the files a PR changed, read at its head commit."""
    manifests, locks, missing = [], {}, []
    for path in changed:
        base = path.rsplit("/", 1)[-1]
        if _skip(path) or not (base == "package.json" or base in LOCKS):
            continue
        try:
            text = http.get_bytes(f"https://api.github.com/repos/{repo}/contents/{quote(path)}?ref={sha}",
                                  accept="application/vnd.github.raw").decode("utf-8", "replace")
        except (Permanent, Refused, Transient) as e:
            missing.append(f"{path}: {type(e).__name__}")
            continue
        if base == "package.json":
            mf = facts.manifest(path, text)
            if mf:
                manifests.append(mf)
        else:
            lk = facts.lock(path, text)
            if lk:
                locks[path] = lk
    return {"manifests": sorted(manifests, key=lambda m: m["path"]), "locks": locks, "unreadable": missing}


def snapshot(http: Http, repo: str, base_sha: str, head_sha: str, changed: list[str], tarball_max: int = TARBALL_MAX) -> dict:
    tarball = http.get_bytes(f"https://codeload.github.com/{repo}/tar.gz/{base_sha}", accept="application/x-gzip",
                             max_bytes=tarball_max, cache=False)
    return {"repo": repo, "base_sha": base_sha, "head_sha": head_sha, "base": read_base(tarball),
            "head": read_head(http, repo, head_sha, changed)}
