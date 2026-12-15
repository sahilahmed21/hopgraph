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
    "flag_major": "Flag every major bump",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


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
    transfer_root = root.parent / "typescript6"
    transfer = score(read(transfer_root / "predictions-all.json"), label_dir(transfer_root / "cases"))
    return {"scores": scores, "paired": paired, "replays": {"peer": public_case(peer), "gap": public_case(gap)},
            "misses": misses, "transfer": {k: transfer[k][:2] for k in ("recall", "false_positive_rate")}}


if __name__ == "__main__":
    Path("proveit/web/upgrade-proof.json").write_text(json.dumps(build(ROOT), ensure_ascii=False, indent=2) + "\n",
                                                       encoding="utf-8")
