"""Reporter: a PR comment built from a template and the Findings, with the graph path that fired each one. No model writes any of it,
so every sentence is a fact the graph returned (nothing for `check_citations` to catch)."""
from __future__ import annotations

from .rules import Verdict

_ADVICE = {"R1": "Declare the package in package.json, or stop importing it.",
           "R2": "Raise the pinned Node version, or hold the upgrade until the runtime pin moves.",
           "R3": "Upgrade the plugin to a release whose peer range includes the new version, or hold the upgrade.",
           "R6": "Regenerate the lockfile in this PR so the frozen install passes."}


def render(pkg: str, to_version: str | None, v: Verdict) -> str:
    head = f"### Upgrade impact: {pkg}" + (f" to {to_version}" if to_version else "")
    if v.state == "cannot_determine":
        return f"{head}\n\nCannot determine: {v.reason}. No claim is made."
    if v.state == "no_finding":
        return f"{head}\n\nNo finding. The checks (undeclared imports, engines, peer ranges, lockfile) found nothing that would fail the install or build. This is not a guarantee: tests and lint rules are not modelled."
    lines = [head, "", f"{len(v.findings)} finding(s) that are likely to fail CI:", ""]
    for f in v.findings:
        lines += [f"- **{f.rule}** `{f.subject}`: {f.detail}", f"  - graph path: `{' -> '.join(f.path)}`", f"  - fix: {_ADVICE.get(f.rule, 'Review before merging.')}"]
    return "\n".join(lines)
