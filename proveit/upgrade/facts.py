"""Pure extractors: text in, facts out. No network, no clock, no randomness: the same snapshot always gives the same facts.

Manifest   {path, name, deps, dev, peer, engines, workspaces}
Lock       {kind, resolved: {package: [versions]}} from package-lock.json, pnpm-lock.yaml or yarn.lock (v1 and berry)
Imports    [(file, package)] for bare specifiers in JS/TS source: static import/export-from, require(), dynamic import()
Pins       runtime versions the repo pins: .nvmrc, .node-version, .tool-versions, workflow node-version, engines.node
An unreadable input yields None, never a partial guess, so a rule can abstain."""
from __future__ import annotations

import json
import re
from builtins import any as _any

NODE_BUILTINS = frozenset("""assert async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel dns domain
events fs http http2 https inspector module net os path perf_hooks process punycode querystring readline repl stream string_decoder
sys timers tls trace_events tty url util v8 vm wasi worker_threads zlib test sqlite""".split())
SRC_EXT = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte")
_IMPORT = re.compile(r"""(?:^|[;\s])(?:import|export)\s+(?:[^'"`;]*?\s+from\s+)?['"]([^'"\n]+)['"]|require\(\s*['"]([^'"\n]+)['"]\s*\)|import\(\s*['"]([^'"\n]+)['"]\s*\)""")


def package_of(spec: str) -> str | None:
    """The package a bare specifier names (`@scope/pkg/sub` -> `@scope/pkg`), or None for relative, absolute, node: or alias-like."""
    if spec.startswith((".", "/", "~", "#", "node:", "http:", "https:", "data:")) or spec in NODE_BUILTINS:
        return None
    parts = spec.split("/")
    if spec.startswith("@"):
        return "/".join(parts[:2]) if len(parts) >= 2 and parts[1] else None
    root = parts[0]
    return None if root in NODE_BUILTINS or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", root) else root


def manifest(path: str, text: str) -> dict | None:
    try:
        d = json.loads(text)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    for k in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "engines", "scripts"):
        if not isinstance(d.get(k), dict):
            d[k] = {}
    ws = d.get("workspaces")
    ws = ws.get("packages", []) if isinstance(ws, dict) else (ws or [])
    return {"path": path, "name": d.get("name"), "deps": d.get("dependencies") or {}, "dev": d.get("devDependencies") or {},
            "peer": d.get("peerDependencies") or {}, "optional": d.get("optionalDependencies") or {},
            "engines": d.get("engines") or {}, "workspaces": ws, "packageManager": d.get("packageManager"),
            "scripts": {k: v for k, v in (d.get("scripts") or {}).items() if isinstance(v, str)}}


def declared(manifests: list[dict]) -> set[str]:
    return {n for m in manifests for k in ("deps", "dev", "peer", "optional") for n in m[k]}


def lock_npm(text: str) -> dict | None:
    try:
        d = json.loads(text)
    except ValueError:
        return None
    res: dict[str, set] = {}
    for key, v in (d.get("packages") or {}).items():
        if "node_modules/" in key and isinstance(v, dict) and v.get("version") and not v.get("link"):
            res.setdefault(key.rsplit("node_modules/", 1)[1], set()).add(v["version"])
    if not res:  # lockfileVersion 1
        def walk(deps):
            for n, v in (deps or {}).items():
                if isinstance(v, dict) and v.get("version"):
                    res.setdefault(n, set()).add(v["version"])
                    walk(v.get("dependencies"))
        walk(d.get("dependencies"))
    return {"kind": "npm", "resolved": {k: sorted(v) for k, v in res.items()}} if res else None


_PNPM_KEY = re.compile(r"^\s{2}'?/?((?:@[^/@\s']+/)?[^@\s'/]+)[@/](\d[^\s':(]*)(?:\([^:]*\))?'?:\s*$")


def lock_pnpm(text: str) -> dict | None:
    """Entries under `packages:` / `snapshots:` keyed `/name@1.2.3`, `name@1.2.3` or `/name/1.2.3`."""
    res: dict[str, set] = {}
    section = None
    for line in text.splitlines():
        if re.match(r"^\S", line):
            section = line.split(":")[0]
            continue
        if section in ("packages", "snapshots"):
            m = _PNPM_KEY.match(line)
            if m:
                res.setdefault(m.group(1), set()).add(m.group(2))
    return {"kind": "pnpm", "resolved": {k: sorted(v) for k, v in res.items()}} if res else None


def lock_yarn(text: str) -> dict | None:
    res: dict[str, set] = {}
    names: list[str] = []
    for line in text.splitlines():
        if line and not line.startswith((" ", "#")) and line.rstrip().endswith(":"):
            names = []
            for spec in line.rstrip()[:-1].split(","):
                spec = spec.strip().strip('"')
                m = re.match(r"^((?:@[^/@]+/)?[^@]+)@", spec)
                if m:
                    names.append(m.group(1))
        else:
            m = re.match(r'^\s+version:?\s+"?([^"\s]+)"?\s*$', line)
            if m and names:
                for n in names:
                    res.setdefault(n, set()).add(m.group(1))
    return {"kind": "yarn", "resolved": {k: sorted(v) for k, v in res.items()}} if res else None


def lock(path: str, text: str) -> dict | None:
    base = path.rsplit("/", 1)[-1]
    return {"package-lock.json": lock_npm, "npm-shrinkwrap.json": lock_npm, "pnpm-lock.yaml": lock_pnpm,
            "yarn.lock": lock_yarn}.get(base, lambda _t: None)(text)


def imports(path: str, text: str) -> list[tuple[str, str]]:
    if not path.endswith(SRC_EXT):
        return []
    out, seen = [], set()
    for m in _IMPORT.finditer(text):
        pkg = package_of(next(g for g in m.groups() if g))
        if pkg and pkg not in seen:
            seen.add(pkg)
            out.append((path, pkg))
    return out


def pins(files: dict[str, str]) -> dict[str, str]:
    """{runtime: version-or-range} from the repo's own files. Keys: node."""
    found: dict[str, str] = {}
    for path, text in files.items():
        base = path.rsplit("/", 1)[-1]
        if base in (".nvmrc", ".node-version"):
            v = text.strip().lstrip("v").split()[0] if text.strip() else ""
            if re.match(r"^\d+(\.\d+){0,2}$", v):
                found.setdefault("node", v)
        elif base == ".tool-versions":
            m = re.search(r"^nodejs\s+(\d+(?:\.\d+){0,2})", text, re.M)
            if m:
                found.setdefault("node", m.group(1))
        elif path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
            m = re.search(r"node-version:\s*['\"]?(\d+(?:\.\d+){0,2})['\"]?\s*(?:#.*)?$", text, re.M)
            if m:
                found.setdefault("node", m.group(1))
    return found


def npmrc(text: str) -> dict[str, str]:
    """Root .npmrc settings that change whether a peer conflict is fatal."""
    keep = {"legacy-peer-deps", "strict-peer-dependencies", "strict-peer-deps", "engine-strict", "auto-install-peers"}
    out = {}
    for ln in text.splitlines():
        k, sep, v = ln.partition("=")
        if sep and k.strip() in keep:
            out[k.strip()] = v.strip().lower()
    return out


CI_PEER_FLAG = re.compile(r"legacy-peer-deps|--force\b|--no-strict-peer|strict-peer-dependencies[= ]+false|--ignore-engines|--no-engine-strict")


def ci_flags(workflows: dict[str, str]) -> bool:
    """Do CI workflows or scripts install with a flag that turns peer conflicts into warnings?"""
    return any(CI_PEER_FLAG.search(t) for t in workflows.values())


CI_FROZEN = re.compile(r"\bnpm ci\b|frozen-lockfile|--immutable|yarn install --frozen|bun install --frozen")


def ci_frozen(workflows: dict[str, str]) -> bool:
    """Do CI workflows install from the lockfile without being allowed to change it?"""
    return any(CI_FROZEN.search(t) for t in workflows.values())
