#!/usr/bin/env bash
# One container: HydraDB (graph-node) on a fresh store, then the API. Render's free disk is wiped on every sleep, and
# HydraDB 0.5.0 cannot write to a reused store, so the store is rebuilt on each boot (same as Argus and Vigencia).
set -euo pipefail
STORE=/tmp/hydradb/store
mkdir -p "$STORE"
find "$STORE" -mindepth 1 -delete
TOKEN=$(python3 -c "import secrets; print(secrets.token_hex(16))")
printf '%s\n' "$TOKEN" > /tmp/hydradb/auth-token && chmod 600 /tmp/hydradb/auth-token
export PROVEIT_HYDRA_TOKEN="$TOKEN" HYDRA_URI="bolt://127.0.0.1:7687"
CLOUD_PROVIDER=local LOCAL_PATH="$STORE" GRAPH_NAMESPACE=default GRAPH_ID=default GRAPH_CELL_ID=cell-0 \
GRAPH_CELLS=cell-0 GRAPH_NODE_ID=node-0 GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 GRAPH_AUTH_TOKEN_FILE=/tmp/hydradb/auth-token \
GRAPH_ALLOW_PLAINTEXT=true GRAPH_DATA_CACHE_BYTES="${GRAPH_DATA_CACHE_BYTES:-16777216}" RUST_LOG=warn \
/usr/local/bin/graph-node &
HYDRA_PID=$!
trap 'kill $HYDRA_PID 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do
  kill -0 "$HYDRA_PID" 2>/dev/null || { echo "graph-node exited" >&2; exit 1; }
  curl -sf http://127.0.0.1:9090/readyz >/dev/null 2>&1 && break
  sleep 1
done
curl -sf http://127.0.0.1:9090/readyz >/dev/null || { echo "HydraDB not ready after 60 s" >&2; exit 1; }
if [ -n "${VQS_SLICE_URL:-}" ]; then
  # live Q&A slice: fetched over https and kept only if its sha256 matches; on any failure the host still serves the page and /api/diff
  python -c "import os; from proveit.vqs_live import fetch_slice; fetch_slice(os.environ['VQS_SLICE_URL'], os.environ['VQS_SLICE_SHA256'], '/tmp/vqs-slice.npz')" \
    && export VQS_SLICE=/tmp/vqs-slice.npz || echo "slice not loaded: Q&A stays off" >&2
fi
exec "$@"
