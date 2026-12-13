"""CI gate: the rebuilt benchmark samples must hash to the committed manifests (same questions, same text)."""
import json
import sys

pairs = [("data/manifest.json", json.load(open("bench/frozen.json", encoding="utf-8"))["data_manifest"]),
         ("data2wiki/manifest.json", json.load(open("bench/data2wiki-manifest.json", encoding="utf-8"))),
         ("data2wiki-c/manifest.json", json.load(open("bench/data2wiki-c-manifest.json", encoding="utf-8")))]
bad = 0
for path, want in pairs:
    got = json.load(open(path, encoding="utf-8"))["sha256"]
    ok = got == want["sha256"]
    bad += not ok
    print(("ok  " if ok else "DIFF"), path, got)
sys.exit(1 if bad else 0)
