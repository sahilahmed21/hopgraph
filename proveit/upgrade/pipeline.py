"""One path from a Snapshot to a Verdict, shared by the benchmark runner and the live route so they cannot drift."""
from __future__ import annotations

from . import facts, graph, registry, rules
from .semver import parse
from .http import Http

REG_CAP = 150


def readable(snap: dict) -> bool:
    b, h = snap["base"], snap["head"]
    return bool(b["locks"] and (h["locks"] or h["manifests"])) and not h["unreadable"]


def registry_for(http: Http, snap: dict, pkg: str) -> dict:
    """Registry facts for the bumped package and every resolved package named after it (plugins and configs that peer-depend on it).
    shortcut: dependents are found by name; upgrade to a reverse-peer index if a package pair needs dependents named otherwise."""
    b, h = snap["base"], snap["head"]
    resolved = {n for lk in (h["locks"] or b["locks"]).values() for n in lk["resolved"]}
    stem = pkg.split("/")[-1]
    names = sorted({n for n in resolved if stem in n} | {pkg})[:REG_CAP]
    return {n: registry.packument(http, n) for n in names}


def evaluate(http: Http, snap: dict, pkg: str) -> tuple[rules.Verdict, str | None, graph.DictGraph]:
    reg = registry_for(http, snap, pkg)
    rs = graph.rows(snap, reg, pkg)
    g = graph.DictGraph(rs)
    g.source_rows = rs  # the live check hands the same rows to SelfGraph for its own base-to-head diff
    v = rules.evaluate(g, pkg, readable=readable(snap))
    return v, rules.new_version(g, pkg), g


def bumped(snap: dict) -> list[dict]:
    """Packages whose declared range changes major between the base and head manifests of the same path."""
    import re

    def major(r: str):
        m = re.search(r"\d+", r or "")
        return int(m.group()) if m else None

    base = {m["path"]: m for m in snap["base"]["manifests"]}
    out = []
    for hm in snap["head"]["manifests"]:
        bm = base.get(hm["path"])
        if not bm:
            continue
        for k in ("deps", "dev", "peer", "optional"):
            for name, new in hm[k].items():
                old = bm[k].get(name)
                if old and old != new and major(old) is not None and major(new) is not None and major(new) > major(old):
                    out.append({"pkg": name, "from": old, "to": new, "path": hm["path"]})
    # A bump can also arrive through a catalog or an overrides file, where package.json keeps its range; the lockfile shows it.
    def top(locks):
        res: dict[str, str] = {}
        for lk in locks.values():
            for k, vs in lk["resolved"].items():
                for v in vs:
                    try:
                        if k not in res or parse(v) > parse(res[k]):
                            res[k] = v
                    except ValueError:
                        continue
        return res

    declared_names = facts.declared(snap["head"]["manifests"] or snap["base"]["manifests"])
    old, new = top(snap["base"].get("locks", {})), top(snap["head"].get("locks", {}))
    seen = {b["pkg"] for b in out}
    for name in sorted(declared_names - seen):
        if name in old and name in new and parse(new[name])[0] > parse(old[name])[0]:
            out.append({"pkg": name, "from": old[name], "to": new[name], "path": "lockfile"})
    return sorted({(b["pkg"]): b for b in out}.values(), key=lambda b: b["pkg"])
