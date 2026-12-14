#!/usr/bin/env bash
# Keeps the live demo up: every 60 s it starts the HydraDB containers if they stopped, and restarts the demo server
# (scripts/serve_demo.sh) if /api/meta or a screening read fails. Run it in a terminal that has the provider env set
# (PROVEIT_AZURE_*, PROVEIT_HYDRA_TOKEN, READER, EMBEDDER) and leave it open:  bash scripts/watchdog.sh
# It cannot restart Docker Desktop itself; if `docker ps` fails it only logs.
set -u
PORT=${PORT:-8077}
CONTAINERS=${CONTAINERS:-"deploy-hydradb-1 hydradb-w3"}
log() { echo "$(date '+%F %T') $*"; }
healthy() {
  curl -fs -m 20 "http://127.0.0.1:$PORT/api/meta" >/dev/null &&
  curl -fs -m 30 -X POST "http://127.0.0.1:$PORT/api/screen" -H 'content-type: application/json' -d '{"name":"Selim II"}' | grep -q '"relatives":\[{'
}
while true; do
  if docker ps >/dev/null 2>&1; then
    for c in $CONTAINERS; do
      docker ps --format '{{.Names}}' | grep -qx "$c" || { log "starting $c"; docker start "$c" >/dev/null; sleep 20; }
    done
  else
    log "docker engine not answering"
  fi
  if ! healthy; then
    log "demo server unhealthy, restarting"
    pkill -f "proveit serve" 2>/dev/null || true
    sleep 3
    nohup bash scripts/serve_demo.sh >> results/serve.log 2>&1 &
    sleep 40
  fi
  sleep 60
done
