PY ?= python
N_TUNE ?= 50
# N_EVAL is deliberately unset: eval size is not decided yet. Run: make data N_EVAL=150
N_EVAL ?=
SEED ?= 0

.PHONY: case-graphs verify-upgrade charts test data tune serve eval-2wiki serve-2wiki

test:
	$(PY) -m pytest -q

data:
	@test -n "$(N_EVAL)" || (echo "set N_EVAL, e.g. make data N_EVAL=150" && exit 2)
	$(PY) -m proveit data --n-tune $(N_TUNE) --n-eval $(N_EVAL) --seed $(SEED)

# Reproduce reported numbers offline from the cache. FRESH=1 calls the providers (needs keys and money).
# Set READER and EMBEDDER (provider specs, e.g. gemini:<model>); models are not decided yet.
RUN_ID ?= main
SPLIT ?= eval
BUDGET ?= 1000
ARMS ?= closed,bm25,dense,hybrid,dsge,dsge-dict
HYDRA_URI ?= bolt://127.0.0.1:7687
# MuSiQue is the default benchmark; `make eval-2wiki` / `make serve-2wiki` switch all four to 2WikiMultiHopQA.
DATA ?= data
NAMESPACE ?= full
SNAPSHOT ?= results/snapshot.jsonl
INGEST_LOG ?= results/graph-gate.ingest.sqlite
MODE := $(if $(FRESH),fresh,replay)

.PHONY: eval recall
recall:
	$(PY) -m proveit recall --split $(SPLIT) --budget $(BUDGET)

eval:
	@test -n "$(READER)" || (echo "set READER, e.g. make eval READER=gemini:<model> EMBEDDER=gemini:<model>" && exit 2)
	$(PY) -m proveit eval --split $(SPLIT) --arms $(ARMS) --reader $(READER) $(if $(EMBEDDER),--embedder $(EMBEDDER)) --budget $(BUDGET) --mode $(MODE) --run-id $(RUN_ID) --hydra-uri $(HYDRA_URI) --data $(DATA) --namespace $(NAMESPACE) --snapshot $(SNAPSHOT)

# Declared DSGE grid on the tune split, graph read from HydraDB. Writes bench/frozen.json and bench/tune-grid.md.
tune:
	$(PY) -m proveit tune --embedder $(EMBEDDER) --hydra-uri $(HYDRA_URI)

serve:
	$(PY) -m proveit serve --reader $(READER) --embedder $(EMBEDDER) --hydra-uri $(HYDRA_URI) --data $(DATA) --namespace $(NAMESPACE) --ingest-log $(INGEST_LOG) $(SERVE_ARGS)

# 2WikiMultiHopQA: 500 dev questions in split eval, graph in HydraDB namespace w2, frozen setting from MuSiQue tune.
W2 = DATA=data2wiki NAMESPACE=w2 SNAPSHOT=results/w2-snapshot.jsonl INGEST_LOG=results/w2.ingest.sqlite
eval-2wiki:
	$(MAKE) eval $(W2) SPLIT=eval RUN_ID=w2-eval

serve-2wiki:
	$(MAKE) serve $(W2) SERVE_ARGS="--examples-split eval --results-db results/replay.sqlite --outcomes-run w2-eval-1-replay"

# Retrieval latency under load: replay w2-eval-1 against HydraDB at 1, 4, 8 and 16 questions in flight (bench/load.md).
load:
	for c in 1 4 8 16; do $(PY) -m proveit eval --split eval --arms dense,dsge --reader $(READER) --embedder $(EMBEDDER) --budget 1000 --mode replay --run-id w2-load-c$$c --concurrency $$c --hydra-uri $(HYDRA_URI) --data data2wiki --namespace w2 --snapshot results/w2-snapshot.jsonl --results results/latency.sqlite --reference dense; done
	$(PY) scripts/load_table.py results/latency.sqlite w2-load-c1 w2-load-c4 w2-load-c8 w2-load-c16

# VersionQA-Software (bench/prereg-vqs.md). Replays every reader and judge call from the cache at $0; FRESH=1 spends money.
# The graph arm needs HydraDB on VQS_URI loaded with `scripts/run_vqs.sh graph`; without it use ARMS_VQS without `graph`.
ARMS_VQS ?= naive,hybrid,vfilter,vfilter-diff,graph-dict
VQS_URI ?= bolt://127.0.0.1:7693
eval-vqs:
	$(PY) -m proveit.vqs_eval eval --split test --run-id vqs-replay --arms $(ARMS_VQS) --mode $(MODE) --hydra-uri $(VQS_URI) --results results/vqs-replay.sqlite --reader $(READER) --embedder $(EMBEDDER)
	$(PY) -m proveit.vqs_eval report --run-id vqs-replay --results results/vqs-replay.sqlite --out results/report-vqs-replay.md

# Redraw the README charts from the committed reports (no model call).
case-graphs:
	python scripts/export_case_graphs.py

charts:
	python scripts/make_charts.py

# Reproduce the VersionQA test numbers from the published replay bundle (downloads about 216 MB, spends nothing).
verify-vqs:
	bash scripts/verify_vqs.sh

# Recompute the upgrade-impact scores offline from the committed bundle (no network, no spend): rules, labeler and scorer re-run on the frozen snapshots.
verify-upgrade:
	PYTHONPATH=. $(PY) -m bench.upgrade.bundle verify eslint bench/upgrade/data/eslint10-v3
	PYTHONPATH=. $(PY) -m bench.upgrade.bundle verify eslint bench/upgrade/data/eslint10-v3 v1
	PYTHONPATH=. $(PY) -m bench.upgrade.bundle verify eslint bench/upgrade/data/eslint10-fresh

# Review what changed between two folders of markdown docs (needs HydraDB: HYDRA_URI, PROVEIT_HYDRA_TOKEN).
try:
	PYTHONPATH=. python -m scripts.try_review $(OLD) $(NEW)
