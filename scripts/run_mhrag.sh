#!/usr/bin/env bash
# Runs the pre-registered MultiHop-RAG experiment (bench/prereg-mhrag.md) end to end, with hard spend limits.
#   1. rebuild the seeded subset and check its hashes against bench/mhrag-manifest.json
#   2. extract the graph live into SQLite (cap $4.0), then replay the cache into a fresh HydraDB namespace `mh`
#   3. mh-tune-1 (cap $0.8), then mh-eval-1 (cap $1.8), each once
# Total spend is read back from the ledger after every stage; the script stops if it reaches $7.5 (the hard limit is $8).
# Needs in the environment: PROVEIT_AZURE_ENDPOINT, PROVEIT_AZURE_API_KEY, PROVEIT_AZURE_API_VERSION.
# Resumable: every stage skips itself if its output already exists. Run from the repo root with the venv python on PATH.
set -euo pipefail

READER=${READER:-azure:gpt-5.4-mini-assistant-dev}
EMBEDDER=${EMBEDDER:-azure:text-embedding-3-small}
LEDGER=results/mh-results.sqlite
LIMIT=7.5
PORT=7692
export PROVEIT_PRICES="{\"$READER\":[0.5,2.0],\"$EMBEDDER\":[0.02,0.0]}"
export PROVEIT_HYDRA_TOKEN=$(cat deploy/token.txt)
: "${PROVEIT_AZURE_ENDPOINT:?}" "${PROVEIT_AZURE_API_KEY:?}" "${PROVEIT_AZURE_API_VERSION:?}"
mkdir -p results

spend() { python scripts/spend.py "$LEDGER" "$LIMIT" || { echo "SPEND LIMIT REACHED, stopping"; exit 2; }; }

# 1. data
python -m proveit data-mhrag --max-chunks 1400 --seed 0 --n-tune 200 > results/mh-data.json
python - <<'EOF'
import json
a, b = json.load(open("data_mhrag/manifest.json")), json.load(open("bench/mhrag-manifest.json"))
assert a == b, "subset differs from the pre-registered manifest"
print("subset matches bench/mhrag-manifest.json")
EOF

# 2. extraction (live, capped), then HydraDB
if [ ! -f results/mh.done-extract ]; then
  python -m proveit ingest --extractor "$READER" --data data_mhrag --cache cache --store results/mh.sqlite \
    --snapshot results/mh-snapshot.jsonl --log results/mh.ingest.sqlite --ledger "$LEDGER" --namespace mh \
    --mode live --run-id mh-ingest --concurrency 4 --cap-usd 4.0
  touch results/mh.done-extract
fi
spend

if ! docker ps --format '{{.Names}}' | grep -qx hydradb-mh; then
  docker rm -f hydradb-mh >/dev/null 2>&1 || true
  rm -f results/mh-hydra.ingest.sqlite results/mh.done-hydra  # a stale load log would skip chunks the new container never got
  MSYS_NO_PATHCONV=1 docker run -d --name hydradb-mh --restart unless-stopped --user 0:0 -p 127.0.0.1:$PORT:7687 \
    -v hydra-mh:/data -v "$(pwd)/deploy/token.txt:/token.txt:ro" \
    -e CLOUD_PROVIDER=local -e LOCAL_PATH=/data -e GRAPH_NAMESPACE=local -e GRAPH_ID=default -e GRAPH_CELL_ID=cell-0 \
    -e GRAPH_CELLS=cell-0 -e GRAPH_DATA_PATH=data -e GRAPH_ALLOW_PLAINTEXT=true -e GRAPH_AUTH_TOKEN_FILE=/token.txt \
    -e GRAPH_DATA_CACHE_BYTES=268435456 -e GRAPH_DATA_CACHE_DIR=/var/cache/slatedb -e GRAPH_NODE_ID=node-0 \
    -e GRAPH_BOLT_ADDR=0.0.0.0:7687 -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
    -e GRAPH_HTTP_ADDR=0.0.0.0:8443 -e GRAPH_ADMIN_ADDR=0.0.0.0:9090 -e RUST_MIN_STACK=33554432 -e RUST_LOG=info \
    ghcr.io/hydra-db/hydradb:0.5.0
  sleep 20
fi
if [ ! -f results/mh.done-hydra ]; then
  # replay = cache only, a miss is a failure and costs nothing
  python -m proveit ingest --extractor "$READER" --data data_mhrag --cache cache --hydra-uri bolt://127.0.0.1:$PORT \
    --log results/mh-hydra.ingest.sqlite --ledger "$LEDGER" --namespace mh --mode replay --run-id mh-hydra-load --concurrency 4
  touch results/mh.done-hydra
fi
spend

# 3. the two registered runs
run_eval() {  # split run-id cap
  [ -f "results/report-$2.md" ] && return 0
  python -m proveit eval --split "$1" --arms closed,bm25,dense,hybrid,dsge,dsge-dict --reader "$READER" --embedder "$EMBEDDER" \
    --budget 1000 --mode live --run-id "$2" --reference dense --cap-usd "$3" --hydra-uri bolt://127.0.0.1:$PORT --data data_mhrag \
    --namespace mh --snapshot results/mh-snapshot.jsonl --results "$LEDGER" --concurrency 4
}
run_eval tune mh-tune-2 0.8
spend
run_eval eval mh-eval-2 1.8
spend
echo "done: results/report-mh-tune-2.md results/report-mh-eval-2.md"
