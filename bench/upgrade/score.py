"""Scorer: joins predictions to gold. Abstentions count as misses for recall and are reported separately; nothing is dropped."""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def score(preds: dict, labels: dict, split: str | None = None) -> dict:
    ids = [i for i in preds if i in labels and labels[i]["gold"] and (split is None or labels[i]["split"] == split)]
    red = [i for i in ids if labels[i]["gold"] == "red"]
    green = [i for i in ids if labels[i]["gold"] == "green"]
    flag = lambda i: preds[i]["state"] == "breaks"
    tp = sum(flag(i) for i in red)
    fp = sum(flag(i) for i in green)
    cls_hit = Counter(); cls_n = Counter()
    for i in red:
        k = labels[i]["klass"]; cls_n[k] += 1
        cls_hit[k] += any(f["klass"] in labels[i].get("classes", [k]) for f in preds[i]["findings"])
    return {"n": len(ids), "red": len(red), "green": len(green),
            "recall": [tp, len(red), round(tp / len(red), 3) if red else None, wilson(tp, len(red))],
            "false_positive_rate": [fp, len(green), round(fp / len(green), 3) if green else None, wilson(fp, len(green))],
            "precision": [tp, tp + fp, round(tp / (tp + fp), 3) if tp + fp else None],
            "abstained": sum(preds[i]["state"] == "cannot_determine" for i in ids),
            "per_class_recall": {k: [cls_hit[k], cls_n[k]] for k in sorted(cls_n)},
            "missed": [{"repo": labels[i]["repo"], "klass": labels[i]["klass"], "pred": preds[i]["state"]} for i in red if not flag(i)],
            "false_alarms": [{"repo": labels[i]["repo"], "rules": [f["rule"] for f in preds[i]["findings"]]} for i in green if flag(i)]}


if __name__ == "__main__":
    from bench.upgrade.label import label_dir
    root = Path(sys.argv[1])
    print(json.dumps(score(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), label_dir(root / "cases"), sys.argv[3] if len(sys.argv) > 3 else None),
                     indent=1, ensure_ascii=False))
