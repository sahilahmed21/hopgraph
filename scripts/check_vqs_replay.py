"""Fail unless a replayed VersionQA run reproduces the accuracy of every arm in a committed report.

Usage: python scripts/check_vqs_replay.py <replay results.sqlite> <run_id> <bench/report-vqs-test-1.md>"""
import re
import sqlite3
import sys

db, run, report = sys.argv[1:4]
got = dict(sqlite3.connect(db).execute(
    "SELECT arm, ROUND(AVG(correct),3) FROM vqs_answers WHERE run_id=? AND error IS NULL GROUP BY arm", (run,)).fetchall())
n = dict(sqlite3.connect(db).execute("SELECT arm, COUNT(*) FROM vqs_answers WHERE run_id=? AND error IS NULL GROUP BY arm", (run,)))
want = {m.group(1): float(m.group(2)) for m in re.finditer(r"^\| ([\w-]+) \| ([\d.]+) \| [\d.]+ \| \d+ \|", open(report, encoding="utf-8").read(), re.M)}
bad = [f"{a}: replay {got.get(a)} vs report {want.get(a)}" for a in got if want.get(a) is None or abs(got[a] - want[a]) > 0.0005]
print({a: (got[a], n[a]) for a in sorted(got)})
if not got or bad:
    sys.exit("replay differs from the committed report: " + "; ".join(bad or ["no rows"]))
print("every replayed arm matches the committed report")
