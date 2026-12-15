"""python -m bench.upgrade.compare <data_dir> <split>
Scores every predictions-<arm>-<split>.json (and the detector's predictions-<split>.json) on the same gold cases, with paired
bootstrap intervals for the detector minus each control. Cases an arm abstains on count as not flagged."""
from __future__ import annotations

import json
import os
import random
import sys
from pathlib import Path

from bench.upgrade.label import label_dir
from bench.upgrade.score import score


def paired(a: dict, b: dict, labels: dict, split: str, metric: str, n: int = 2000, seed: int = 7) -> list:
    ids = [i for i in a if i in b and labels.get(i, {}).get("gold") and split in ("all", labels[i]["split"])]
    flag = lambda p, i: p[i]["state"] == "breaks"

    def stat(sample):
        def one(p):
            tp = sum(flag(p, i) for i in sample if labels[i]["gold"] == "red")
            fp = sum(flag(p, i) for i in sample if labels[i]["gold"] == "green")
            red = sum(labels[i]["gold"] == "red" for i in sample)
            green = sum(labels[i]["gold"] == "green" for i in sample)
            return {"recall": tp / red if red else 0.0, "fpr": fp / green if green else 0.0,
                    "precision": tp / (tp + fp) if tp + fp else 0.0}[metric]
        return one(a) - one(b)
    rng = random.Random(seed)
    ds = sorted(stat([rng.choice(ids) for _ in ids]) for _ in range(n))
    return [round(stat(ids), 3), round(ds[int(.025 * n)], 3), round(ds[int(.975 * n)], 3)]


def main(root: Path, split: str) -> None:
    labels = label_dir(root / "cases")
    if os.environ.get("STRICT_GREEN"):  # sensitivity: a green needs a success check from a real CI app, not only third-party scanners
        from bench.upgrade.label import EXERCISE
        ci = {"github-actions", "circleci", "travis-ci", "azure-pipelines", "gitlab", "buildkite", "jenkins", "appveyor"}
        for i, v in labels.items():
            if v["gold"] == "green":
                heads = json.loads((root / "cases" / i / "case.json").read_text(encoding="utf-8"))["head_checks"]
                if not any(c["conclusion"] == "success" and c["app"] in ci and EXERCISE.search(c["name"]) for c in heads):
                    v["gold"] = None
    arms ={"detector": json.loads((root / f"predictions-{split}.json").read_text(encoding="utf-8"))}
    for f in sorted(root.glob(f"predictions-*-{split}.json")):
        arms[f.stem[len("predictions-"):-len(split) - 1]] = json.loads(f.read_text(encoding="utf-8"))
    ids = sorted(set.intersection(*[set(p) for p in arms.values()]))  # sorted: set order is hash-randomised, which moved the bootstrap
    for name, p in arms.items():
        s = score({i: p[i] for i in ids}, labels, None if split == "all" else split)
        print(f"{name:14s} n={s['n']} recall={s['recall'][2]} fpr={s['false_positive_rate'][2]} precision={s['precision'][2]} abstained={s['abstained']}")
    for name, p in arms.items():  # arms that record a meter (the RAG arms): measured cost and wall time per case
        m = [p[i]["meter"] for i in ids if "meter" in p[i] and "usd" in p[i]["meter"]]
        if m:
            ms = sorted(x["llm_ms"] + x["retrieve_ms"] for x in m)
            print(f"{name:14s} per case: metered usd mean {sum(x['usd'] for x in m) / len(m):.4f}, "
                  f"latency p50 {ms[len(ms) // 2]} ms p95 {ms[int(.95 * len(ms))]} ms, mean prompt tokens {sum(x['in_tok'] for x in m) // len(m)}")
    for name, p in arms.items():
        if name != "detector":
            print("detector minus", name, {m: paired({i: arms['detector'][i] for i in ids}, {i: p[i] for i in ids}, labels, split, m)
                                           for m in ("recall", "fpr", "precision")})


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
