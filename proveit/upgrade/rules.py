"""Typed joins over the case graph. Each rule returns Findings carrying the graph path that fired it.
No LLM, no outcome data. Rules were fixed on dev repos only (see bench/upgrade/protocol.json)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .graph import Graph
from .semver import parse, satisfies


@dataclass(frozen=True)
class Finding:
    rule: str            # R1 phantom | R2 engines | R3 peers | R6 stale lock
    klass: str           # failure class the rule predicts: MISSING_MODULE | ENGINE | PEER
    subject: str
    detail: str
    path: tuple = field(default_factory=tuple)


@dataclass(frozen=True)
class Verdict:
    state: str           # breaks | no_finding | cannot_determine
    findings: tuple = ()
    reason: str = ""


def _norm(v: str) -> str:
    parts = v.split(".")
    return ".".join((parts + ["0", "0"])[:3]) if all(p.isdigit() for p in parts) else v


def r1_phantom(g: Graph, pkg: str) -> list[Finding]:
    """A file imports P, no manifest declares P, P was resolved before the bump and is not resolved after."""
    declared = g.declared("base") | g.declared("head")
    before, after = g.resolved("base"), g.resolved("head")
    out = []
    for p in sorted(before):
        if p == pkg or p in declared or p in after:
            continue
        files = g.importers(p)
        if files:
            out.append(Finding("R1", "MISSING_MODULE", p, f"{len(files)} file(s) import {p}; undeclared and no longer resolved",
                               (f"file:{files[0]}", f"IMPORTS", f"package:{p}", "RESOLVES_TO(base) retired at head")))
    return out


def new_version(g: Graph, pkg: str) -> str | None:
    after, before = g.resolved("head").get(pkg, set()), g.resolved("base").get(pkg, set())
    new = sorted(after - before, key=parse)
    return new[-1] if new else None


def r2_engines(g: Graph, pkg: str, ver: str) -> list[Finding]:
    rng, pin = g.engine(pkg, ver), g.pin()
    if not rng or not pin:
        return []
    try:
        ok = satisfies(_norm(pin), rng)
    except ValueError:
        return []
    return [] if ok else [Finding("R2", "ENGINE", pkg, f"{pkg}@{ver} needs node {rng}; repo pins {pin}",
                                  (f"packageversion:{pkg}@{ver}", "REQUIRES_ENGINE", "runtime:node", "PINS_RUNTIME"))]


def r3_peers(g: Graph, pkg: str, ver: str) -> list[Finding]:
    """A package resolved at head peer-requires `pkg` in a range that excludes the new version but included the old one."""
    if not g.peer_fatal():
        return []  # pnpm/yarn/legacy-peer-deps only warn on an unsatisfied peer
    out = []
    olds = g.resolved("base").get(pkg, set())
    for name, vers in sorted(g.resolved("head").items()):
        for v in sorted(vers):
            rng = g.peers(name, v).get(pkg)
            if not rng:
                continue
            try:
                if satisfies(ver, rng):
                    continue
                if olds and not any(satisfies(o, rng) for o in olds):
                    continue  # already incompatible before the bump
            except ValueError:
                continue
            out.append(Finding("R3", "PEER", name, f"{name}@{v} peer-requires {pkg} {rng}; PR resolves {pkg}@{ver}",
                               (f"packageversion:{name}@{v}", "PEER_REQUIRES", f"package:{pkg}")))
    return out


def r6_stale_lock(g: Graph, pkg: str) -> list[Finding]:
    if not g.lock_stale():
        return []
    return [Finding("R6", "LOCKFILE", pkg, f"PR edits package.json but not the lockfile; CI installs from the frozen lockfile",
                    ("file:package.json", "CHANGED", "package:" + pkg, "lockfile unchanged", "install frozen"))]


def evaluate(g: Graph, pkg: str, *, readable: bool = True) -> Verdict:
    if not readable:
        return Verdict("cannot_determine", reason="head lockfile or manifests unreadable")
    ver = new_version(g, pkg)
    if ver is None:
        return Verdict("cannot_determine", reason=f"{pkg} does not resolve to a new version at head")
    fs = r1_phantom(g, pkg) + r2_engines(g, pkg, ver) + r3_peers(g, pkg, ver) + r6_stale_lock(g, pkg)
    return Verdict("breaks" if fs else "no_finding", tuple(fs))
