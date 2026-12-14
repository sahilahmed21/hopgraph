"""Control arms. None of them uses proveit.upgrade.rules.

flag_major   : predicts a break for every major bump (the base-rate control; what Renovate's own label implies).
llm_notes    : an LLM reads the package's official migration guide plus a plain-text summary of the repo.
llm_notes_reg: same, plus the registry peer/engine table for resolved plugins, i.e. the same facts the graph gets.
               This is the arm that asks whether a structured join beats an LLM given identical facts.
Spend is metered from reported token usage and stops at the cap."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from proveit.upgrade import facts, graph, registry
from proveit.upgrade.http import Http

PRICE_IN, PRICE_OUT = 0.75, 4.5       # USD per million tokens, deliberately above the deployment's list price
SCHEMA = {"type": "object", "properties": {"breaks": {"type": "boolean"}, "klass": {"type": "string", "enum": [
    "PEER", "ENGINE", "MISSING_MODULE", "PLUGIN_API", "CONFIG", "LOCKFILE", "RULE_VIOLATION", "NONE"]}, "why": {"type": "string"}},
    "required": ["breaks", "klass", "why"], "additionalProperties": False}
SYSTEM = ("You review a dependency-upgrade pull request. Decide whether CI will fail on it. Answer from the migration notes and the "
          "repository facts given. Say breaks=false if nothing in them shows a failure. Give the most likely failure class.")


def flag_major(_case: dict) -> dict:
    return {"state": "breaks", "findings": [], "reason": "major bump"}


def repo_text(snap: dict, pkg: str, reg: dict | None) -> str:
    b, h = snap["base"], snap["head"]
    mans = h["manifests"] or b["manifests"]
    lines = [f"Bumped package: {pkg}. Base resolved: {sorted({v for lk in b['locks'].values() for v in lk['resolved'].get(pkg, [])})}.",
             f"Lockfile kinds: {sorted({lk['kind'] for lk in b['locks'].values()})}; lockfile changed in PR: {bool(h['locks'])}.",
             f"Node pin: {b['pins']}; engines: {b['engines_node']}; .npmrc: {b.get('npmrc')}; CI uses frozen install: {b.get('ci_frozen')}.",
             "Manifests (name, deps, devDeps, peerDeps):"]
    for m in mans[:6]:
        lines.append(f"- {m['path']}: deps={json.dumps(m['deps'])[:600]} dev={json.dumps(m['dev'])[:900]} peer={json.dumps(m['peer'])[:300]}")
    lines.append(f"Files importing packages that are not declared in any manifest: " + json.dumps(sorted(
        {(f, p) for f, p in b["imports"] if p not in facts.declared(mans)})[:25]))
    if reg is not None:
        g = graph.DictGraph(graph.rows(snap, reg, pkg))
        ver = next(iter(sorted(g.resolved("head").get(pkg, []))), None)
        lines.append(f"Registry peer ranges on {pkg} for resolved packages (new {pkg} version {ver}):")
        for n, vs in sorted(g.resolved("head").items()):
            for v in sorted(vs):
                pr = g.peers(n, v).get(pkg)
                if pr:
                    lines.append(f"- {n}@{v} peerDependencies {pkg}: {pr}")
        lines.append(f"Registry engines for {pkg}@{ver}: {g.engine(pkg, ver) if ver else None}")
    return "\n".join(lines)


def llm(provider, notes: str, snap: dict, pkg: str, reg: dict | None, cache: Path, ledger: dict, cap_usd: float) -> dict:
    user = f"MIGRATION NOTES\n{notes}\n\nREPOSITORY FACTS\n{repo_text(snap, pkg, reg)}"
    key = hashlib.sha256((SYSTEM + user + provider.model).encode()).hexdigest()
    f = cache / f"{key}.json"
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
    else:
        if ledger["usd"] >= cap_usd:
            return {"state": "cannot_determine", "reason": "spend cap reached", "findings": []}
        r = provider.chat(SYSTEM, user, SCHEMA, None)
        ledger["usd"] += r["in_tok"] * PRICE_IN / 1e6 + r["out_tok"] * PRICE_OUT / 1e6
        ledger["calls"] += 1
        d = json.loads(r["text"])
        f.write_text(json.dumps(d), encoding="utf-8")
    return {"state": "breaks" if d["breaks"] else "no_finding", "reason": d["why"][:300],
            "findings": [{"rule": "LLM", "klass": d["klass"], "subject": pkg, "detail": d["why"][:300], "path": []}] if d["breaks"] else []}
