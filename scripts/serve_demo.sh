#!/usr/bin/env bash
# Starts the public demo exactly as deployed (HydraDB backend, $2.5 cap, 30 questions per minute shared, Pages origin allowed).
# Needs PROVEIT_AZURE_ENDPOINT, PROVEIT_AZURE_API_KEY, PROVEIT_AZURE_API_VERSION, PROVEIT_HYDRA_TOKEN, READER, EMBEDDER in the environment.
set -euo pipefail
export PROVEIT_PRICES="{\"$READER\":[0.5,2.0],\"$EMBEDDER\":[0.02,0.0]}"
exec python -m proveit serve --reader "$READER" --embedder "$EMBEDDER" --hydra-uri "${HYDRA_URI:-bolt://127.0.0.1:7687}" \
  --data data2wiki --namespace w2 --ingest-log results/w2.ingest.sqlite --examples-split eval --results-db results/replay.sqlite \
  --outcomes-run w2-eval-1-replay --port 8077 --cap-usd 2.5 --rate-per-min 30 --behind-proxy --cors-origin https://sahilahmed21.github.io \
  --screen-example "Charles of Valois" --screen-example "Selim II" --screen-example "Tiberius" --screen-example "Ajit Singh" \
  --screen-example "Gerardus Vossius"
