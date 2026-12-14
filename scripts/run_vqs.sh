#!/usr/bin/env bash
# VersionQA-Software run (bench/prereg-vqs.md). Stages are resumable and spend-capped; total stop at $9.
#   ./scripts/run_vqs.sh changes | graph | dev | test | report
# Needs PROVEIT_AZURE_ENDPOINT, PROVEIT_AZURE_API_KEY, PROVEIT_AZURE_API_VERSION in the environment.
set -euo pipefail
READER=${READER:-azure:gpt-5.4-mini-assistant-dev}
EMBEDDER=${EMBEDDER:-azure:text-embedding-3-small}
LEDGER=results/vqs-results.sqlite
LIMIT=9
PORT=7693
export PROVEIT_PRICES="{\"$READER\":[0.5,2.0],\"$EMBEDDER\":[0.02,0.0]}"
export PROVEIT_HYDRA_TOKEN=$(cat deploy/token.txt)
: "${PROVEIT_AZURE_ENDPOINT:?}" "${PROVEIT_AZURE_API_KEY:?}" "${PROVEIT_AZURE_API_VERSION:?}"
mkdir -p results
spend() { python scripts/spend.py "$LEDGER" "$LIMIT" || { echo "SPEND LIMIT REACHED, stopping"; exit 2; }; }
vq() { python -m proveit.vqs_eval "$@" --reader "$READER" --embedder "$EMBEDDER" --results "$LEDGER" --hydra-uri bolt://127.0.0.1:$PORT; }

case "${1:?stage}" in
changes)
  vq changes --run-id vqs-changes --cap-usd 2.5 --concurrency 6; spend ;;
graph)
  if ! docker ps --format '{{.Names}}' | grep -qx hydradb-vqs; then
    docker rm -f hydradb-vqs >/dev/null 2>&1 || true
    docker volume rm hydra-vqs >/dev/null 2>&1 || true
    MSYS_NO_PATHCONV=1 docker run -d --name hydradb-vqs --restart unless-stopped --user 0:0 -p 127.0.0.1:$PORT:7687 \
      -v hydra-vqs:/data -v "$(pwd)/deploy/token.txt:/token.txt:ro" \
      -e CLOUD_PROVIDER=local -e LOCAL_PATH=/data -e GRAPH_NAMESPACE=local -e GRAPH_ID=default -e GRAPH_CELL_ID=cell-0 \
      -e GRAPH_CELLS=cell-0 -e GRAPH_DATA_PATH=data -e GRAPH_ALLOW_PLAINTEXT=true -e GRAPH_AUTH_TOKEN_FILE=/token.txt \
      -e GRAPH_DATA_CACHE_BYTES=268435456 -e GRAPH_DATA_CACHE_DIR=/var/cache/slatedb -e GRAPH_NODE_ID=node-0 \
      -e GRAPH_BOLT_ADDR=0.0.0.0:7687 -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
      -e GRAPH_HTTP_ADDR=0.0.0.0:8443 -e GRAPH_ADMIN_ADDR=0.0.0.0:9090 -e RUST_MIN_STACK=33554432 -e RUST_LOG=info \
      ghcr.io/hydra-db/hydradb:0.5.0
    sleep 20
  fi
  vq graph --run-id vqs-graph ;;
dev)
  vq eval --split dev --run-id vqs-dev-1 --arms naive,vfilter,vfilter-diff,graph,graph-dict --cap-usd 1.2 --judge-cap-usd 0.3; spend
  vq report --run-id vqs-dev-1 --out results/report-vqs-dev-1.md ;;
test)
  vq eval --split test --run-id vqs-test-1 --arms naive,hybrid,vfilter,vfilter-diff,graph,graph-dict --cap-usd 5.0 --judge-cap-usd 1.5 --concurrency 6; spend
  vq report --run-id vqs-test-1 --out results/report-vqs-test-1.md ;;
*) echo "unknown stage"; exit 1 ;;
esac
