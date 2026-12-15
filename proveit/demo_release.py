"""Build a Pages artifact from completed benchmark rows without a serving process."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.parse import quote, urlsplit

from .app import WEB


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _index(path: Path, key: str, expected_hash: str) -> dict:
    raw = path.read_bytes()
    if _sha(raw) != expected_hash:
        raise ValueError(f"{path.name} does not match the corpus manifest")
    items = [json.loads(line) for line in raw.splitlines() if line.strip()]
    index = {row[key]: row for row in items}
    if len(index) != len(items):
        raise ValueError(f"{path.name} contains duplicate {key} values")
    return index


def _case(selection, question, corpus, rows):
    if set(rows) != {"dense", "dsge"} or any(row["error"] for row in rows.values()):
        raise ValueError(f"{selection['id']} needs two successful benchmark arms")
    gold = question["gold_pids"]
    arms = {}
    for arm, row in rows.items():
        pids = json.loads(row["pids_json"])
        if not pids or len(set(pids)) != len(pids) or not row["answer"]:
            raise ValueError(f"{selection['id']} has an invalid {arm} answer or context")
        if int(set(gold) <= set(pids)) != row["all_gold"]:
            raise ValueError(f"{selection['id']} coverage disagrees with the benchmark")
        arms[arm] = {"answer": row["answer"], "pids": pids, "exact_match": bool(row["em"])}
    signature = [rows[a][k] for k in ("all_gold", "em") for a in ("dense", "dsge")]
    if signature != selection["expected"] or selection["default_source"] not in gold:
        raise ValueError(f"{selection['id']} no longer matches its reviewed outcome")
    ids = dict.fromkeys([*gold, *arms["dense"]["pids"], *arms["dsge"]["pids"]])
    if missing := set(ids) - corpus.keys():
        raise ValueError(f"{selection['id']} references unknown passages: {sorted(missing)}")
    sources = {}
    for pid in ids:
        title = corpus[pid]["title"]
        sources[pid] = {"title": title, "url": "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"), safe="")}
    return {
        "id": selection["id"], "qid": question["id"], "question": question["question"],
        "label": selection["label"], "note": selection["note"], "gold_pids": gold,
        "default_source": selection["default_source"], "arms": arms, "sources": sources,
    }


def load_recorded_cases(database: Path, data: Path, selection: Path, pin: Path) -> dict:
    manifest = json.loads((data / "manifest.json").read_bytes())
    if manifest != json.loads(pin.read_bytes()):
        raise ValueError("corpus manifest differs from the reviewed manifest")
    chosen = json.loads(selection.read_bytes())
    ids = [item["id"] for item in chosen["cases"]]
    qids = [item["qid"] for item in chosen["cases"]]
    if (not ids or len(set(ids)) != len(ids) or len(set(qids)) != len(qids)
            or chosen["default_case_id"] not in ids or not all(re.fullmatch(r"[a-z0-9-]+", i) for i in ids)):
        raise ValueError("invalid case selection or default case")
    questions = _index(data / "questions.jsonl", "id", manifest["sha256"]["questions.jsonl"])
    corpus = _index(data / "corpus.jsonl", "pid", manifest["sha256"]["corpus.jsonl"])
    data_hash = _sha(json.dumps(manifest["sha256"], sort_keys=True).encode())
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        run = db.execute("SELECT * FROM runs WHERE run_id = ?", (chosen["run_id"],)).fetchone()
        if run is None or run["status"] != "complete" or run["data_hash"] != data_hash:
            raise ValueError("recorded run is missing, incomplete, or belongs to a different corpus")
        config = json.loads(run["config_json"])
        if config["mode"] != "replay" or config["split"] != "eval":
            raise ValueError("the case release requires a completed evaluation replay")
        cases = []
        for item in chosen["cases"]:
            question = questions.get(item["qid"])
            if question is None or question["split"] != config["split"]:
                raise ValueError(f"{item['id']} is outside the recorded evaluation split")
            rows = db.execute(
                "SELECT * FROM answers WHERE run_id = ? AND qid = ? AND arm IN ('dense','dsge')",
                (run["run_id"], item["qid"]),
            )
            cases.append(_case(item, question, corpus, {row["arm"]: row for row in rows}))
    return {
        "schema_version": 1, "dataset": manifest["dataset"], "split": manifest["split_source"],
        "run_id": run["run_id"], "run_commit": run["git_sha"], "data_hash": data_hash,
        "budget_tokens": config["budget"], "default_case_id": chosen["default_case_id"],
        "reports": chosen["reports"], "cases": cases,
    }


def load_docs_case(path: Path) -> dict:
    """The VersionQA documentation case (scripts/make_docs_case.py): same shape as a 2Wiki case, checked for consistency."""
    case = json.loads(path.read_bytes())
    d, g = case["arms"]["dense"]["pids"], case["arms"]["dsge"]["pids"]
    needed = set(case["gold_pids"]) | set(d) | set(g)
    if (not case["gold_pids"] or not set(case["gold_pids"]) <= set(g) or set(case["gold_pids"]) & set(d)
            or not needed <= case["sources"].keys() or case["default_source"] not in case["gold_pids"]
            or not re.fullmatch(r"[a-z0-9-]+", case["id"]) or not case["arms"]["dense"]["answer"]
            or not all(s["url"].startswith("https://") for s in case["sources"].values())):
        raise ValueError("the documentation case is inconsistent")
    return case


def build_release(bundle: dict, out: Path, previous: Path | None = None, live_api: str | None = None) -> str:
    if out.exists():
        raise ValueError(f"{out} already exists; build into a new staging directory")
    if live_api:
        parsed = urlsplit(live_api)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            raise ValueError("live API must be an HTTPS origin")
    out.parent.mkdir(parents=True, exist_ok=True)
    html = (WEB / "index.html").read_text(encoding="utf-8")
    marker = '<script id="demo-release" type="application/json">null</script>'
    if html.count(marker) != 1:
        raise ValueError("web shell has no unique release data marker")
    with tempfile.TemporaryDirectory(prefix=".hopgraph-", dir=out.parent) as temp:
        stage = Path(temp) / "release"
        assets = stage / "static"
        assets.mkdir(parents=True)
        if previous:
            previous_index = (previous / "index.html").read_text(encoding="utf-8")
            # Retain the assets referenced by the preceding shell, including the legacy unversioned ones.
            names = set(re.findall(r'"static/([a-zA-Z0-9._-]+\.(?:js|css|json|svg|png|jpe?g|webp|mp4))"', previous_index))
            names.add("results.json")
            for name in names:
                source = previous / "static" / name
                if source.is_file():
                    shutil.copy2(source, assets / name)
        for name in ("theme.css", "style.css", "depcheck.js", "app.js", "upgrade-live.js", "upgrade-review.js", "eslint-review.json",
                     "upgrade-proof.js", "upgrade-proof.json", "case-graph.js", "case-graphs.json",
                     "results.json", "library.json", "review.json", "deps.json", "analysis.json",
                     "hopgraph-short.mp4", "hopgraph-short-poster.jpg", "headline-dark.svg", "vqs-by-type-dark.svg"):
            content = (WEB / name).read_bytes()
            stem, ext = name.rsplit(".", 1)
            fingerprinted = f"{stem}.{_sha(content)[:16]}.{ext}"
            (assets / fingerprinted).write_bytes(content)
            html = html.replace(f'"static/{name}"', f'"static/{fingerprinted}"')
        release = {**bundle, "live_api": live_api.rstrip("/") if live_api else None,
                   "benchmark_url": re.search(r'data-benchmark-url="([^"]+)"', html)[1]}
        release_id = _sha((html + _json(release)).encode())[:16]
        embedded = _json({**release, "release_id": release_id}).replace("<", "\\u003c")
        (stage / "index.html").write_text(html.replace(marker, marker.replace(">null<", f">{embedded}<")), encoding="utf-8")
        (stage / ".nojekyll").touch()
        stage.rename(out)
    return release_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--data", type=Path, default=Path("data2wiki"))
    parser.add_argument("--selection", type=Path, default=Path("config/demo-cases.json"))
    parser.add_argument("--manifest", type=Path, default=Path("bench/data2wiki-manifest.json"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--docs-case", type=Path, help="optional extra recorded documentation case (bench/case-docs-version.json)")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--live-api")
    args = parser.parse_args()
    bundle = load_recorded_cases(args.db, args.data, args.selection, args.manifest)
    if args.docs_case:
        docs = load_docs_case(args.docs_case)
        if docs["id"] in {c["id"] for c in bundle["cases"]}:
            raise ValueError("duplicate case id")
        bundle["cases"].append(docs)
    release_id = build_release(bundle, args.out, args.previous, args.live_api)
    print(_json({"release_id": release_id, "cases": len(bundle["cases"]), "out": str(args.out)}))


if __name__ == "__main__":
    main()
