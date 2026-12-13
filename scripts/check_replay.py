"""CI gate: a replayed report must match the committed bench report on every accuracy column, arm by arm.

Usage: python scripts/check_replay.py <new report.md> <bench report.md> [<new> <bench> ...]
Only arms present in the new report are compared (CI replays every arm except the HydraDB one, which needs the
database volume; the plain-dict control runs the same algorithm on the same rows). Exits 1 on any difference.
"""
import re
import sys

ROW = re.compile(r"\| (closed|bm25|dense|hybrid|dsge|dsge-dict) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \|")


def table(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        m = ROW.match(line)
        if m and m.group(1) not in out:  # first table: the per-arm summary
            out[m.group(1)] = m.groups()[1:]
    return out


def main(args):
    bad = 0
    for new, ref in zip(args[::2], args[1::2]):
        n, r = table(new), table(ref)
        if not n:
            print(f"{new}: no arm rows"); bad += 1
        for arm, vals in n.items():
            ok = r.get(arm) == vals
            bad += not ok
            print(f"{'ok  ' if ok else 'DIFF'} {ref} {arm}: EM/F1/recall/all-gold {vals} vs {r.get(arm)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
