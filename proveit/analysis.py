"""Two code-computed checks used by scripts/make_analysis.py. No model, no judgment: both read recorded data.

list_recall: of the items a list question needs, how many a ranked search returns in its first k.
scope_violation: whether the context holds a passage from a project or version the question did not name."""


def list_recall(ranked: list[str], gold: set[str], k: int) -> float | None:
    if not gold:
        return None
    return len(set(ranked[:k]) & gold) / len(gold)


def scope_violation(pids: list[str], projects: set[str], versions: set[str], pid_version: dict[str, tuple[str, str]]) -> bool | None:
    cited = [pid_version[p] for p in pids if p in pid_version]
    if not cited:
        return None
    return any(pj not in projects or v not in versions for pj, v in cited)
