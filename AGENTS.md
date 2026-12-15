# Guide for reviewers and AI agents

HopGraph: version-aware retrieval and a source-backed upgrade review for documentation, on HydraDB 0.5.0 and SelfGraph.

## Claims and where to check them

| Claim | Evidence | Check |
|---|---|---|
| VersionQA-Software: 0.826 (graph) vs 0.636 (vector RAG), +0.190 [+0.112, +0.272], 706 rows, 508 groups | `bench/report-vqs-test-1.md`, `bench/prereg-vqs.md` | CI step "Replay VersionQA-Software" (`.github/workflows/ci.yml`) replays every arm except HydraDB from release `replay-vqs-v1` and compares to the committed report |
| A plain metadata filter with the same change records ties the graph (0.826 each, same passages on 706/706) | same report, rows `vfilter-diff`, `graph-dict`, `graph` | `scripts/check_vqs_replay.py` |
| On Version Listing a plain filter beats the graph (0.907 vs 0.869) | same report, per-type table | — |
| 2WikiMultiHopQA: all sources found 62.5% vs 48.4% (dense), F1 +0.063 | `bench/report-w2-eval-1.md`, fresh sample `bench/report-w3-eval-2.md` | `make eval` |
| MuSiQue: no gain; MultiHop-RAG: loss | `bench/report-eval-final-2.md`, `bench/report-mh-eval-2.md` | — |
| Graph retrieval is 11x to 16x slower than dense | `bench/report-w2-latency-c1.md`, VersionQA report | — |
| A question-text router (`dsge-route`) beats both graph arms and `dense-2hop` on w3 (F1 0.638 vs 0.600, 0.598, 0.568) but is exploratory: the per-type pattern was seen on w2 and w3 before the rule was fixed. NOT claimed until a fresh-sample run | `bench/prereg-router.md`, `bench/report-router.md`, `scripts/eval_router.py` |
| Graph expansion on the follow-up query (`dsge-2hop`) finds all gold passages more often than `dense-2hop` and plain graph expansion on w3 (all-gold +0.090 and +0.048, lower bounds above 0) but ties plain graph expansion on F1 (+0.001 [-0.036, +0.037]); "ahead of both" is not claimed | `bench/prereg-2hop.md`, `bench/report-b6-w3.md`, `bench/answers/b6-w3.json.gz` |
| Against a vector arm with one model-written follow-up query (`dense-2hop`) the graph is clearly ahead for one reader, ahead on all-gold (borderline on F1) for a second, and tied for the third | `bench/report-b2-w3.md`, `bench/report-b3-4omini.md`, `bench/report-b3-nano.md`, `bench/prereg-baseline2.md` | `python scripts/answers_bundle.py verify bench/answers/<run>.json.gz data2wiki-c dense-2hop` |
| The question-to-fact link adds 4 questions of 499 over plain graph expansion and is not claimed | `bench/prereg-link.md`, `bench/tune-link.md`, `bench/report-b4-w3.md` | same script on `bench/answers/b4-w3.json.gz` |

## Code map

- `proveit/vqs.py`: question parser, change records, graph load (`graph_sources`, `load_graph`), `Scoped` retrieval.
- `proveit/vqs_eval.py`: reader and judge prompts, arms, report. Splits are frozen; do not re-run the test split.
- `scripts/make_review.py`, `scripts/make_library.py`: generate `proveit/web/review.json` and `library.json` from `data_vqs` and `results/vqs-results.sqlite`.
- `scripts/sg_versions.py`: spike that stores document versions with SelfGraph's `insert.text(facts=..., replace_source=True)`; result in `bench/sgv-spike.md`.
- `proveit/demo_release.py`: builds the static Pages artifact; `proveit/web/`: its source.

## Limits we state

Model-written gold and a same-family judge (93.3% agreement on a 120-answer re-mark, `bench/remark-vqs.md`); the dev gate was missed and waived in a dated amendment before the test split was read; no customer yet.
