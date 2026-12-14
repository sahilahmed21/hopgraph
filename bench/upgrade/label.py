"""Labeler: turns CI outcomes into gold. Separate from proveit.upgrade (no shared code), and rules never import this module.

Gold = red at head AND green at base AND a failed-job log we can classify. Everything else is excluded with a counted reason."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

RED = {"failure", "timed_out", "cancelled_not_counted"}
# first match wins; patterns are generic npm/pnpm/yarn/eslint messages, extended only from dev-split logs
SIGNATURES = [
    ("ENGINE", r"Unsupported engine|ERR_PNPM_UNSUPPORTED_ENGINE|The engine \"node\" is incompatible|EBADENGINE"),
    ("PEER", r"ERESOLVE|ERR_PNPM_PEER_DEP_ISSUES|unmet peer|Could not resolve dependency|peer dep(endency)? (conflict|missing)"),
    ("LOCKFILE", r"ERR_PNPM_OUTDATED_LOCKFILE|frozen-lockfile|npm ci can only install|lockfile.*(out of date|not up to date)|yarn.lock.*needs to be updated"),
    ("MISSING_MODULE", r"Cannot find (module|package)|ERR_MODULE_NOT_FOUND|Module not found: Error: Can't resolve"),
    ("PLUGIN_API", r"is not a function|is not a constructor|Cannot read propert(y|ies) of undefined.*(context|rule)|context\.(getFilename|getSourceCode|getCwd)"),
    ("CONFIG", r"Invalid configuration|ESLint couldn't find|eslint\.config|no longer supported|\.eslintrc|Unexpected top-level property|Key \"[^\"]+\": "),
    ("RULE_VIOLATION", r"✖ \d+ problems?|\d+ errors?,? and \d+ warnings?|\berror\s+.+\s{2,}[@\w/-]+/?[\w-]+$"),
]
_COMPILED = [(k, re.compile(p, re.M)) for k, p in SIGNATURES]


def signature(log: str) -> str:
    for k, rx in _COMPILED:
        if rx.search(log):
            return k
    return "UNKNOWN"


# A green label needs evidence that CI actually installed and exercised the code, not just that nothing failed.
EXERCISE = re.compile(r"build|test|lint|\bci\b|check|verify|install|e2e|compile|typecheck|type-check|validate|unit|jest|vitest|pytest", re.I)


def exercised(checks: list[dict]) -> bool:
    return any(c["conclusion"] == "success" and EXERCISE.search(c["name"]) for c in checks)


def _red(checks: list[dict]) -> list[dict]:
    return [c for c in checks if c["conclusion"] in RED]


def label(case: dict, logs: dict) -> dict:
    head, base = case["head_checks"], case["base_checks"]
    if not any(c["status"] == "completed" for c in head):
        return {"gold": None, "excluded": "no_head_checks"}
    reds = _red(head)
    if not reds:
        if not exercised(head):
            return {"gold": None, "excluded": "green_but_ci_not_exercised"}
        return {"gold": "green", "klass": None, "excluded": None}
    if _red(base):
        return {"gold": None, "excluded": "base_red"}
    if not any(c["conclusion"] == "success" for c in base):
        return {"gold": None, "excluded": "no_base_success"}
    texts = [logs.get(str(c["id"]), "") for c in reds]
    if not any(texts):
        return {"gold": None, "excluded": "no_log"}
    classes = sorted({signature(t) for t in texts if t})
    return {"gold": "red", "klass": next((k for k, _ in SIGNATURES if k in classes), "UNKNOWN") if classes != ["UNKNOWN"] else "UNKNOWN",
            "classes": classes, "excluded": None}


def label_dir(cases_dir: Path) -> dict[str, dict]:
    out = {}
    for d in sorted(cases_dir.iterdir()):
        cj, lj = d / "case.json", d / "logs.json"
        if cj.exists():
            c = json.loads(cj.read_text(encoding="utf-8"))
            out[c["id"]] = {**label(c, json.loads(lj.read_text(encoding="utf-8")) if lj.exists() else {}), "split": c["split"], "repo": c["repo"]}
    return out


def summary(labels: dict) -> dict:
    return {"n": len(labels), "gold": dict(Counter(v["gold"] for v in labels.values())),
            "excluded": dict(Counter(v["excluded"] for v in labels.values() if v["excluded"])),
            "klass": dict(Counter(v.get("klass") for v in labels.values() if v["gold"] == "red")),
            "split": dict(Counter(f"{v['split']}/{v['gold']}" for v in labels.values() if v["gold"]))}


if __name__ == "__main__":
    import sys
    print(json.dumps(summary(label_dir(Path(sys.argv[1]))), indent=1, default=str))
