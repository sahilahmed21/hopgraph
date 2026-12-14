# Pre-registration: MultiHop-RAG (news) run

This file is committed and pushed before any model call on this dataset. The run happens once, and its result is reported whatever it shows. Nothing in the method changes between the 2Wiki runs and this one.

## Why

The two earlier benchmarks are general Wikipedia questions. The hackathon brief asks for a benchmark that fits the use case, and lists "news and intel: who is connected to whom, event timelines" as an industry. MultiHop-RAG (Tang and Yang 2024, arXiv 2401.15391) is a public RAG benchmark of 609 real news articles and 2,556 multi-hop queries with gold answers and gold evidence. It is licensed ODC-By (Hugging Face dataset card, `yixuantt/MultiHopRAG`).

## Split rule (the dataset has no official split)

The organisers answered on Discord that a custom seeded split on a single evaluation set is acceptable if train and test stay reasonable, diverse and not overfit. We follow that. The rule below uses only the dataset's own fields and the extraction budget; it never looks at any model, retrieval or graph result.

1. Download `MultiHopRAG.json` and `corpus.json` (SHA256 in `bench/mhrag-manifest.json`).
2. Drop the 301 null queries (the answer is always "Insufficient information."). The reader prompt is fixed and was frozen for the 2Wiki runs, so it cannot abstain, and retrieval cannot be scored on a query with no evidence.
3. Cut every article into chunks of about 120 words on paragraph breaks. The chunk title is `source, date, headline`, so every arm sees the same metadata. A query's gold chunks are the chunks containing its evidence facts verbatim. (All 6,084 evidence facts occur verbatim in their article.)
4. Walk the 2,255 remaining queries in seeded random order (seed 0). Keep a query while the chunks of all kept articles stay within 1,400. This is a cost cap: extraction is the main spend. It keeps 688 queries over 68 articles and 1,400 chunks.
5. Draw 200 of the kept queries for a tune split (seed 1, stratified by query type). The other 488 are the eval split, and every one is used.
- Command: `python -m proveit data-mhrag --max-chunks 1400 --seed 0 --n-tune 200`. Expected hashes: `bench/mhrag-manifest.json`, copied from `data_mhrag/manifest.json`.
- The seed was not changed after seeing the data. Other seeds were not tried.
- The corpus is 68 articles, not the full 609. Retrieval from a smaller corpus is easier, so absolute scores are not comparable to published full-corpus numbers. The comparison between arms is on identical text.

## Frozen method (unchanged)

- DSGE setting: `bench/frozen.json` (seeds 5, lam 0.6, hub_cap 10, budget 1000), chosen on MuSiQue tune.
- Extractor and reader: `azure:gpt-5.4-mini-assistant-dev`. Embedder: `azure:text-embedding-3-small`.
- Graph: SelfGraph extraction into SQLite, then replayed from cache into a fresh HydraDB namespace `mh`.
- Same packer (1,000-token context), prompt, metrics and paired statistics as the 2Wiki runs. Yes/no answers are scored by the same exact-match and F1 normalisation.
- The tune split is a pipeline check: it is run once, with all arms, and reported. DSGE is not tuned on it and no setting changes after seeing it. If the pipeline is broken (for example an empty graph), the fix is recorded here as an amendment and the run is repeated.

## Runs

1. `mh-tune-1`: split `tune`, arms `closed,bm25,dense,hybrid,dsge,dsge-dict`, budget 1000, reference `dense`.
2. `mh-eval-1`: split `eval`, same arms, same settings, run once. The eval run happens whatever `mh-tune-1` shows.

## Hypotheses and decision rule

- H1 (primary): DSGE all-gold minus dense all-gold on the eval split is greater than 0. All-gold means every needed source is in the context ("source completeness"). Confirmed if the paired 95% bootstrap CI lower bound is above 0.
- H2: DSGE F1 minus dense F1 is greater than 0, same rule.
- H3: the plain-dict control `dsge-dict` matches `dsge` on every question.
- Descriptive, no predicted direction: all arms, per query type (inference, comparison, temporal), EM, evidence recall, latency, cost per question. Per-type results are reported in full and none is picked as the headline.
- Questions with reader errors are dropped from pairing in every arm and counted.

If H1 fails, the README states that the graph did not beat dense on MultiHop-RAG.

## Budget (hard limit $8 in total, all Azure)

Estimate: extraction about $2.8 (1,400 chunks at about $0.002; the 2Wiki extraction cost $0.0012 per paragraph), tune run about $0.5, eval run about $1.2. Hard caps per run: ingest `--cap-usd 4.0`, `mh-tune-1` `--cap-usd 0.8`, `mh-eval-1` `--cap-usd 1.8`, which sum to $6.6. `scripts/spend.py` sums the ledger and the runner script stops if the total reaches $7.5. A run that hits its cap is reported as incomplete, not rescued with more money.

## Known limits, stated now

- About half of the eval queries (247 of 488: comparison and temporal) are yes/no, so accuracy has a high floor; evidence metrics carry more signal.
- The kept queries cluster on popular topics because articles overlap across queries.
- A 68-article corpus, a single reader model and one run.

## Amendment 1 (Dec 14, 13:40 IST, written before any rerun): incomplete HydraDB load

What happened. Docker Desktop crashed during the first HydraDB load. I deleted the half-loaded container and its volume and started a fresh one, but the load log `results/mh-hydra.ingest.sqlite` survived the crash and still listed 1,128 chunks as loaded. The second load therefore skipped them ("attempted 272, skipped 1128") and the fresh HydraDB held only 272 of 1,400 chunks. `mh-tune-1` and `mh-eval-1` were run against that store.

Effect. Only the `dsge` arm reads HydraDB, so its numbers in `mh-tune-1` and `mh-eval-1` are invalid. The other five arms, including the in-memory mirror `dsge-dict`, read the full 1,400-chunk store and are valid. The mismatch between `dsge` and `dsge-dict` (violating H3) is what exposed the fault.

Action. Move the stale log aside, load a fresh container, check the loaded entity count against the SQLite store, and rerun both splits as `mh-tune-2` and `mh-eval-2` with the same frozen method, arms, data and caps. Reader calls for the other arms hit the call cache, so they cost nothing. This is a repair of an infrastructure fault, not a change to the method, and no result was used to choose it. The first runs' reports are kept in the repo as `bench/mhrag-run1-*` with the invalid `dsge` column marked, and the README reports both. If the load is not complete again, the run is reported as failed.

## Results (Dec 14, recorded as registered; corrected runs `mh-tune-2`, `mh-eval-2`)

Reports: `bench/report-mh-tune-2.md`, `bench/report-mh-eval-2.md`. The first runs are kept as `bench/report-mh-*-1-invalid-dsge.md`; their `dsge` column is invalid (Amendment 1), the other columns are identical to the corrected runs.

The reload loaded all 1,400 of 1,400 chunks. `dsge` and `dsge-dict` now match on every question (H3 holds).

On the eval split (488 questions, paired against `dense`):

- H1 fails. DSGE all-gold minus dense all-gold is -0.033 [-0.051, -0.014].
- H2 fails. DSGE F1 minus dense F1 is -0.008 [-0.029, +0.012].
- BM25 reaches all-gold +0.070 [+0.043, +0.096] over dense; hybrid +0.043 [+0.025, +0.064]. F1 differences for both are not distinguishable from zero.
- Closed-book F1 is 0.692, because about half the questions are yes/no. Evidence metrics carry the signal on this benchmark.

Reading. On news articles with this 68-article subset, graph expansion from dense seeds did not beat dense retrieval or lexical retrieval at the same context budget. We report this as a negative result. We did not change the method, the arms or the split after seeing it.

Spend for this benchmark: $4.37 (extraction $2.23, tune run $0.95, eval run $1.19). The second runs cost $0 because the reader replies were cached.
