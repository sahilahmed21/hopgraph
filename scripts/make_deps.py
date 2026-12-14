"""Write proveit/web/deps.json: removal, deprecation and breaking-change lines per release (proveit/depscan.py).

    python scripts/make_deps.py            # reads data_vqs/corpus.jsonl, writes proveit/web/deps.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from proveit import depscan  # noqa: E402


def main() -> None:
    corpus = ROOT / "data_vqs" / "corpus.jsonl"
    rows = [json.loads(line) for line in corpus.read_text(encoding="utf-8").splitlines() if line.strip()]
    deps = depscan.build(rows)
    out = {"source": "data_vqs (VersionQA-Software revision 6b76a11a), keyword scan of full release notes", "projects": deps}
    path = ROOT / "proveit" / "web" / "deps.json"
    path.write_text(json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    n = sum(len(v["x"]) for p in deps.values() for v in p.values())
    print(f"{path}: {len(deps)} projects, {sum(len(p) for p in deps.values())} releases, {n} findings, {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
