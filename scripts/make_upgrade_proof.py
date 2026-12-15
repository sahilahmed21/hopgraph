"""Export public upgrade proof from the committed predictions and CI labels."""
import ast
import json
from pathlib import Path

from bench.upgrade.label import label_dir
from bench.upgrade.score import score, wilson

ROOT = Path("bench/upgrade/data/eslint10-v3")
ARMS = {
    "detector": "HopGraph rules",
    "llm_notes_reg": "Model + notes + registry facts",
    "llm_notes": "Model + release notes",
    "rag_bm25": "Retrieval (keyword) + model",
    "rag_dense": "Retrieval (embeddings) + model",
    "flag_major": "Flag every major bump",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cost_lines(path):
    """Measured metered cost and wall time per case for the arms that record them (the retrieval arms)."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if " per case: " in line:
            arm, rest = line.split(" per case: ", 1)
            m = __import__("re").search(r"usd mean ([\d.]+), latency p50 (\d+) ms p95 (\d+) ms, mean prompt tokens (\d+)", rest)
            out[arm.strip()] = {"usd": float(m[1]), "p50_ms": int(m[2]), "p95_ms": int(m[3]), "prompt_tokens": int(m[4])}
    return out


def fresh_round(root):
    """Second pre-registered round on repositories never collected, tuned on or scored before."""
    labels = label_dir(root / "cases")
    names = {"detector": "predictions-all.json", "flag_major": "predictions-flag_major-all.json",
             "llm_notes_reg": "predictions-llm_notes_reg-all.json", "rag_bm25": "predictions-rag_bm25-all.json",
             "rag_dense": "predictions-rag_dense-all.json"}
    arms = {k: read(root / f) for k, f in names.items()}
    ids = sorted(set.intersection(*(set(p) for p in arms.values())))
    scores = {}
    for key, predictions in arms.items():
        result = score({i: predictions[i] for i in ids}, labels)
        result["precision"].append(wilson(*result["precision"][:2]))
        scores[key] = {k: v for k, v in result.items() if k not in {"missed", "false_alarms", "per_class_recall"}} | {"name": ARMS[key]}
    paired = {}
    for line in (root / "compare-all.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("detector minus "):
            _, _, arm, values = line.split(" ", 3)
            paired[arm] = ast.literal_eval(values)
    return {"scores": scores, "paired": paired, "cost": cost_lines(root / "compare-all.txt")}


def build(root):
    labels = label_dir(root / "cases")
    arms = {key: read(root / ("predictions-test.json" if key == "detector" else f"predictions-{key}-test.json"))
            for key in ARMS}
    ids = sorted(set.intersection(*(set(predictions) for predictions in arms.values())))
    scores = {}
    for key, predictions in arms.items():
        result = score({i: predictions[i] for i in ids}, labels, "test")
        result["precision"].append(wilson(*result["precision"][:2]))
        scores[key] = {k: v for k, v in result.items() if k not in {"missed", "false_alarms"}} | {"name": ARMS[key]}

    def public_case(case_id):
        case = read(root / "cases" / case_id / "case.json")
        label = labels[case_id]
        prediction = arms["detector"][case_id]
        url = f"https://github.com/{case['repo']}/pull/{case['number']}"
        return {"id": case_id, "repo": case["repo"], "number": case["number"], "url": url, "checks": url + "/checks",
                "state": prediction["state"], "reason": prediction["reason"], "findings": prediction["findings"],
                "observed": label["klass"]}

    test_red = [i for i in ids if labels.get(i, {}).get("gold") == "red" and labels[i]["split"] == "test"]
    detector = arms["detector"]
    peer = next(i for i in test_red if labels[i]["klass"] == "PEER" and any(
        f["klass"] == "PEER" for f in detector[i]["findings"]))
    gap = next(i for i in test_red if detector[i]["state"] == "cannot_determine")
    misses = [public_case(i) for i in test_red if detector[i]["state"] != "breaks"]
    paired = {}
    for line in (root / "compare-test.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("detector minus "):
            _, _, arm, values = line.split(" ", 3)
            paired[arm] = ast.literal_eval(values)
    fresh = fresh_round(root.parent / "eslint10-fresh")
    transfer_root = root.parent / "typescript6"
    transfer = score(read(transfer_root / "predictions-all.json"), label_dir(transfer_root / "cases"))
    return {"scores": scores, "paired": paired, "replays": {"peer": public_case(peer), "gap": public_case(gap)},
            "misses": misses, "fresh": fresh, "cost": cost_lines(root / "compare-test.txt"), "transfer": {k: transfer[k][:2] for k in ("recall", "false_positive_rate")}}


if __name__ == "__main__":
    Path("proveit/web/upgrade-proof.json").write_text(json.dumps(build(ROOT), ensure_ascii=False, indent=2) + "\n",
                                                       encoding="utf-8")
