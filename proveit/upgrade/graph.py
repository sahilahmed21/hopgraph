"""Case graph: facts about one repo at two times, queried by the rules.

Entities: package:NAME, packageversion:NAME@VER, file:PATH, runtime:node.
Relations: IMPORTS(file->package), DECLARES(package, source=manifest), RESOLVES_TO(package->packageversion, side),
PEER_REQUIRES(packageversion->package {range}), REQUIRES_ENGINE(packageversion->runtime {range}), PINS_RUNTIME(runtime {version}).

`Graph` is the query contract the rules use. DictGraph is the control backend; HydraGraph (hydra_graph.py) implements the same
contract over SelfGraph/HydraDB, and `parity` proves the two answer every query identically on a case."""
from __future__ import annotations

from typing import Protocol

from . import facts
from .semver import parse, satisfies


def infer_head(snap: dict, registry: dict[str, dict], pkg: str) -> dict[str, list[str]] | None:
    """When the PR changes no lockfile, CI installs fresh: pkg resolves to the newest stable version its head manifest range allows;
    everything else stays as in the base lock. Returns the head resolved map, or None if it cannot be inferred."""
    ranges = [m[k][pkg] for m in snap["head"]["manifests"] for k in ("deps", "dev", "peer", "optional") if pkg in m[k]]
    if not ranges:
        return None
    best = None
    for v in registry.get(pkg, {}):
        if "-" in v or "+" in v:
            continue
        try:
            if all(satisfies(v, r) for r in ranges) and (best is None or parse(v) > parse(best)):
                best = v
        except ValueError:
            continue
    if best is None:
        return None
    res: dict[str, set] = {}
    for lk in snap["base"]["locks"].values():
        for k, vs in lk["resolved"].items():
            res.setdefault(k, set()).update(vs)
    res[pkg] = {best}
    return {k: sorted(v) for k, v in res.items()}


def peer_fatal(snap: dict, rule_v: int = 2) -> bool:
    """Does an unsatisfied peer range stop the install? npm: yes unless legacy-peer-deps. pnpm and yarn: only if configured strict."""
    rc = snap["base"].get("npmrc", {})
    if snap["base"].get("ci_peer_flag"):
        return False
    locks = snap["head"]["locks"] or snap["base"]["locks"]
    kind = next(iter(locks.values()), {}).get("kind")
    if kind == "npm":  # v2 (dev-derived): a peer conflict stops CI only where CI installs frozen (`npm ci`); else it is a warning
        return rc.get("legacy-peer-deps") != "true" and (rule_v == 1 or bool(snap["base"].get("ci_frozen")))
    return rc.get("strict-peer-dependencies") == "true" or rc.get("strict-peer-deps") == "true"


def lock_stale(snap: dict) -> bool:
    """The PR edits manifests but not the lockfile, and install runs frozen (pnpm freezes by default under CI), so install rejects it."""
    if snap["head"]["locks"] or not snap["head"]["manifests"]:
        return False
    kind = next(iter(snap["base"]["locks"].values()), {}).get("kind")
    return kind == "pnpm" or bool(snap["base"].get("ci_frozen"))


def rows(snap: dict, registry: dict[str, dict], pkg: str | None = None, rule_v: int = 2) -> list[tuple]:
    """Flatten a Snapshot plus registry data into (relation, subject, object, attrs) rows. Pure and deterministic.
    `registry` maps package -> {version: {peer, engines, deps, bin}}; only packages that are resolved are used."""
    out: list[tuple] = []
    base, head = snap["base"], snap["head"]
    for f, imported in base["imports"]:
        out.append(("IMPORTS", f, imported, {}))
    for side, manifests, locks in (("base", base["manifests"], base["locks"]),
                                   ("head", head["manifests"] or base["manifests"], head["locks"] or base["locks"])):
        for n in sorted(facts.declared(manifests)):
            out.append(("DECLARES", side, n, {}))
        merged: dict[str, set] = {}
        for lk in locks.values():
            for k, vs in lk["resolved"].items():
                merged.setdefault(k, set()).update(vs)
        if side == "head" and not head["locks"] and pkg:
            inf = infer_head(snap, registry, pkg)
            merged = {k: set(v) for k, v in (inf or {}).items()}
        for k in sorted(merged):
            for v in sorted(merged[k]):
                out.append(("RESOLVES_TO", side, f"{k}@{v}", {}))
    out.append(("LOCK_STALE", "yes" if lock_stale(snap) else "no", "", {}))
    out.append(("PEER_POLICY", "fatal" if peer_fatal(snap, rule_v) else "warn", "", {}))
    if base["pins"].get("node"):
        out.append(("PINS_RUNTIME", base["pins"]["node"], "node", {}))
    seen = {o for r, _, o, _ in out if r == "RESOLVES_TO"}
    for pv in sorted(seen):
        name, _, ver = pv.rpartition("@")
        meta = (registry.get(name) or {}).get(ver)
        if not meta:
            continue
        for p, rng in sorted(meta["peer"].items()):
            out.append(("PEER_REQUIRES", pv, p, {"range": rng}))
        if meta["engines"].get("node"):
            out.append(("REQUIRES_ENGINE", pv, "node", {"range": meta["engines"]["node"]}))
    return out


class Graph(Protocol):
    def importers(self, pkg: str) -> list[str]: ...
    def declared(self, side: str) -> set[str]: ...
    def resolved(self, side: str) -> dict[str, set[str]]: ...
    def peers(self, pkg: str, ver: str) -> dict[str, str]: ...
    def engine(self, pkg: str, ver: str) -> str | None: ...
    def pin(self) -> str | None: ...
    def peer_fatal(self) -> bool: ...
    def lock_stale(self) -> bool: ...


class DictGraph:
    def __init__(self, rs: list[tuple]):
        self._imp: dict[str, list[str]] = {}
        self._decl: dict[str, set[str]] = {"base": set(), "head": set()}
        self._res: dict[str, dict[str, set[str]]] = {"base": {}, "head": {}}
        self._peer: dict[tuple, dict[str, str]] = {}
        self._eng: dict[tuple, str] = {}
        self._pin: str | None = None
        self._fatal = False
        self._stale = False
        for rel, s, o, a in rs:
            if rel == "IMPORTS":
                self._imp.setdefault(o, []).append(s)
            elif rel == "DECLARES":
                self._decl[s].add(o)
            elif rel == "RESOLVES_TO":
                n, _, v = o.rpartition("@")
                self._res[s].setdefault(n, set()).add(v)
            elif rel == "PEER_REQUIRES":
                n, _, v = s.rpartition("@")
                self._peer.setdefault((n, v), {})[o] = a["range"]
            elif rel == "REQUIRES_ENGINE":
                n, _, v = s.rpartition("@")
                self._eng[(n, v)] = a["range"]
            elif rel == "LOCK_STALE":
                self._stale = s == "yes"
            elif rel == "PEER_POLICY":
                self._fatal = s == "fatal"
            elif rel == "PINS_RUNTIME":
                self._pin = s

    def importers(self, pkg): return sorted(set(self._imp.get(pkg, [])))
    def declared(self, side): return set(self._decl[side])
    def resolved(self, side): return {k: set(v) for k, v in self._res[side].items()}
    def peers(self, pkg, ver): return dict(self._peer.get((pkg, ver), {}))
    def engine(self, pkg, ver): return self._eng.get((pkg, ver))
    def pin(self): return self._pin
    def peer_fatal(self): return self._fatal
    def lock_stale(self): return self._stale


def parity(a: Graph, b: Graph, probes: list[tuple[str, str]]) -> list[str]:
    """Diff two backends over every query the rules can make; [] means identical."""
    bad = []
    for side in ("base", "head"):
        if a.declared(side) != b.declared(side):
            bad.append(f"declared/{side}")
        if a.resolved(side) != b.resolved(side):
            bad.append(f"resolved/{side}")
    if a.pin() != b.pin():
        bad.append("pin")
    if a.peer_fatal() != b.peer_fatal():
        bad.append("peer_fatal")
    if a.lock_stale() != b.lock_stale():
        bad.append("lock_stale")
    for p, v in probes:
        if a.peers(p, v) != b.peers(p, v):
            bad.append(f"peers/{p}@{v}")
        if a.engine(p, v) != b.engine(p, v):
            bad.append(f"engine/{p}@{v}")
    for pkg in a.resolved("base"):
        if a.importers(pkg) != b.importers(pkg):
            bad.append(f"importers/{pkg}")
    return bad
