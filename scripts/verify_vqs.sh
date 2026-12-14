#!/usr/bin/env bash
# Reproduce the VersionQA-Software test numbers from the published replay bundle: no provider key, no spend.
# Downloads release replay-vqs-v1 (about 216 MB), checks its SHA-256, replays every arm except the HydraDB one from the
# recorded model calls, and fails if any arm's accuracy differs from bench/report-vqs-test-1.md.
#   scripts/verify_vqs.sh [workdir]        needs: gh (logged in or GH_TOKEN), python 3.12 with `pip install -e .[dev]`
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
work="${1:-$(mktemp -d)}"
mkdir -p "$work" && cd "$work"
[ -z "$(ls -A .)" ] || { echo "workdir $work is not empty" >&2; exit 2; }
gh release download replay-vqs-v1 -R sahilahmed21/hopgraph --pattern '*.tgz' --pattern SHA256SUMS
sha256sum -c SHA256SUMS
tar -xzf replay-vqs-data.tgz && mkdir cache && tar -xzf replay-vqs-cache.tgz -C cache
python - "$repo/bench/vqs-manifest.json" <<'PY'
import hashlib, json, sys
for f, h in json.load(open(sys.argv[1]))["sha256"].items():
    assert hashlib.sha256(open("data_vqs/" + f, "rb").read()).hexdigest() == h, "hash mismatch " + f
print("data matches the committed manifest")
PY
export PROVEIT_AZURE_ENDPOINT=https://offline.invalid PROVEIT_AZURE_API_KEY=offline PROVEIT_AZURE_API_VERSION=offline PYTHONPATH="$repo"
python -m proveit.vqs_eval eval --split test --run-id verify --arms naive,hybrid,vfilter,vfilter-diff,graph-dict --mode replay \
  --cache cache/cache --results results.sqlite
python "$repo/scripts/check_vqs_replay.py" results.sqlite verify "$repo/bench/report-vqs-test-1.md"
