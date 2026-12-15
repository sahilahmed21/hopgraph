"""HydraDB backend for the case graph, through SelfGraph. Writes the sliced rows as entities and relations in one namespace
per case, then reads them back through `neighbors` into a DictGraph. `parity` against the dict control proves the round trip
loses nothing, and the same rules run unchanged on either backend.

Scheme (SelfGraph requires an entity id to start with the slug of its type):
  case:root  -DECLARES_BASE|DECLARES_HEAD->            package:P
  case:root  -RESOLVES_BASE|RESOLVES_HEAD->            packageversion:P@V
  file:F     -IMPORTS->                                package:P
  packageversion:P@V -PEER_REQUIRES{range}->           package:Q
  packageversion:P@V -REQUIRES_ENGINE{range}->         runtime:node
  case:root  -PINS_RUNTIME{version}->                  runtime:node
  case:root properties: peer_fatal, lock_stale"""
from __future__ import annotations

from .graph import DictGraph

SIDES = {"base": "BASE", "head": "HEAD"}
HUB_LIMIT = 5000


def relevant(rs: list[tuple], pkg: str) -> list[tuple]:
    """Verdict-preserving slice: a free host holds ~1,000 entities, a lockfile has thousands. The rules read resolved/declared only for
    imported packages, the bumped package and packages that carry peer data, and importers only of imported packages."""
    stem = pkg.split("/")[-1]
    imported = {o for r, _, o, _ in rs if r == "IMPORTS"}
    peer_holders = {s.rpartition("@")[0] for r, s, _, _ in rs if r in ("PEER_REQUIRES", "REQUIRES_ENGINE")}
    keep = imported | peer_holders | {pkg}

    def name(r, s, o):
        return (o if r in ("DECLARES", "RESOLVES_TO") else s)

    out = []
    for r, s, o, a in rs:
        if r == "DECLARES" and o not in keep:
            continue
        if r == "RESOLVES_TO" and o.rpartition("@")[0] not in keep:
            continue
        out.append((r, s, o, a))
    return out


def _eid(kind: str, key: str) -> str:
    return f"{kind}:{key}"


def to_facts(rs: list[tuple]) -> dict:
    ents: dict[str, dict] = {"case:root": {"id": "case:root", "type": "Case", "name": "root"}}
    rels = []

    def ent(kind, typ, key):
        i = _eid(kind, key)
        ents.setdefault(i, {"id": i, "type": typ, "name": key})
        return i

    props = {}
    for r, s, o, a in rs:
        if r == "IMPORTS":
            rels.append({"from_entity": ent("file", "File", s), "to_entity": ent("package", "Package", o), "type": "IMPORTS"})
        elif r == "DECLARES":
            rels.append({"from_entity": "case:root", "to_entity": ent("package", "Package", o), "type": f"DECLARES_{SIDES[s]}"})
        elif r == "RESOLVES_TO":
            rels.append({"from_entity": "case:root", "to_entity": ent("packageversion", "PackageVersion", o), "type": f"RESOLVES_{SIDES[s]}"})
        elif r == "PEER_REQUIRES":
            rels.append({"from_entity": ent("packageversion", "PackageVersion", s), "to_entity": ent("package", "Package", o),
                         "type": "PEER_REQUIRES", "properties": {"range": a["range"]}})
        elif r == "REQUIRES_ENGINE":
            rels.append({"from_entity": ent("packageversion", "PackageVersion", s), "to_entity": ent("runtime", "Runtime", o),
                         "type": "REQUIRES_ENGINE", "properties": {"range": a["range"]}})
        elif r == "PINS_RUNTIME":
            rels.append({"from_entity": "case:root", "to_entity": ent("runtime", "Runtime", o), "type": "PINS_RUNTIME", "properties": {"version": s}})
        elif r == "PEER_POLICY":
            props["peer_fatal"] = s == "fatal"
        elif r == "LOCK_STALE":
            props["lock_stale"] = s == "yes"
    ents["case:root"]["properties"] = props
    return {"entities": list(ents.values()), "relations": rels}


async def write(sg, rs: list[tuple]) -> None:
    await sg.insert.facts(to_facts(rs), source_id="case")


async def read(sg, rs_shape: list[tuple]) -> list[tuple]:
    """Read the rows back out of HydraDB. `rs_shape` supplies only which entities to ask about (the imported and peer-carrying
    packages the writer produced), never their relations, so a relation lost in the store shows up as a parity failure."""
    out: list[tuple] = []
    root = await sg.neighbors("case:root", depth=1, direction="out", limit=HUB_LIMIT)
    names = {n.entity.id: n.entity.name for n in root.neighbors}  # SelfGraph lowercases ids; the entity name keeps the original text
    for rel in root.relations:
        t, o = rel.type, names[rel.to_entity]
        if t.startswith("DECLARES_"):
            out.append(("DECLARES", t[9:].lower(), o, {}))
        elif t.startswith("RESOLVES_"):
            out.append(("RESOLVES_TO", t[9:].lower(), o, {}))
        elif t == "PINS_RUNTIME":
            out.append(("PINS_RUNTIME", rel.properties["version"], "node", {}))
    props = root.start.properties
    out.append(("PEER_POLICY", "fatal" if props.get("peer_fatal") else "warn", "", {}))
    out.append(("LOCK_STALE", "yes" if props.get("lock_stale") else "no", "", {}))
    pkgs = sorted({o for r, _, o, _ in rs_shape if r == "IMPORTS"})
    for p in pkgs:
        res = await sg.neighbors(f"package:{p}", depth=1, direction="in", types=["IMPORTS"], limit=HUB_LIMIT)
        nm = {n.entity.id: n.entity.name for n in res.neighbors}
        out += [("IMPORTS", nm[rel.from_entity], p, {}) for rel in res.relations]
    pvs = sorted({o for r, _, o, _ in out if r == "RESOLVES_TO"})
    for pv in pvs:
        res = await sg.neighbors(f"packageversion:{pv}", depth=1, direction="out", limit=HUB_LIMIT)
        nm = {n.entity.id: n.entity.name for n in res.neighbors}
        for rel in res.relations:
            if rel.type == "PEER_REQUIRES":
                out.append(("PEER_REQUIRES", pv, nm[rel.to_entity], {"range": rel.properties["range"]}))
            elif rel.type == "REQUIRES_ENGINE":
                out.append(("REQUIRES_ENGINE", pv, "node", {"range": rel.properties["range"]}))
    return out


async def build(sg, rs: list[tuple], pkg: str) -> tuple[DictGraph, DictGraph]:
    """(control, hydra): both over the same sliced rows; the second is what HydraDB returned."""
    sliced = relevant(rs, pkg)
    await write(sg, sliced)
    return DictGraph(sliced), DictGraph(await read(sg, sliced))
