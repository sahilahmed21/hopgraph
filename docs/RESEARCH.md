# Prove It hackathon: research findings

Date: 2026-12-12. Event: "Prove It: the HydraDB Hackathon", Dec 13 to 15, 9 AM IST, 48 hours, $1,000 total.
Status of evidence is labelled on every finding: **Executed** (we ran it), **Source** (read in code or docs), **Web** (search result, unverified), **Inference**.

## 1. The task and how it is judged

Build on HydraDB (graph database) with SelfGraph (text to graph SDK). Pick an industry, turn its documents into a graph, and beat vector RAG on a public benchmark with the same text and the same LLM. Report accuracy, cost per question and latency per question. `make eval` must rerun every number.

Judging is two equal halves:
- Engineering: a real gain over a fair RAG baseline, a graph doing work a vector index cannot, numbers the judges can rerun.
- Go-to-market: who needs it and would they pay.

Prizes: 1st $500, 2nd $250, 3rd $150, SelfGraph OSS contribution $50, best X article $50.

The previous round (Nov 14 to 16) FAQ asked three engineering questions: right metrics, a defined baseline with genuine improvement (not a one-off), and "would this fall apart on a plain store". Submission was a live link, an open-source repo and a Loom video, plus a public post tagging HydraDB. The deadline was extended by 8 hours that round. This round's submission format is not announced; assume the same.

Contribution rules (Dec 9 announcement): open an issue first, wait for a maintainer to comment `/approved`, then open a PR with `Closes #N` and the AI Assistance section filled in. A PR without an approved issue is closed by a bot. Last round's code bounty required that issue and PR are not "AI slop".

## 2. SelfGraph (Source, plus Executed where noted)

- Version: PyPI `selfgraph` is 0.3.0 and has no `SQLiteStore`. The docs describe main (0.3.1.dev0). Install from git: `pip install "selfgraph @ git+https://github.com/hydra-db/selfgraph.git"`. Executed.
- Levels: `light`, `balanced` (default), `max`. Balanced extraction is spaCy if installed, else regex. Balanced seeds are BM25 plus schema synonyms. `max` needs an LLM and an `embedder=`; it adds LLM extraction, embedding seeds, PPR traversal and embedding rerank. `max_tier` is a cost cap.
- `insert.text(text, source_id=...)` extracts facts and stores the text as chunks. Passages exist only for inserts that carry a `source_id`.
- Extraction runs 4 LLM passes per chunk (entities, relations, preferences, decisions). `llm_tasks` can switch passes off; we ran 2 passes per paragraph. `extraction/extractor.py`.
- Extraction runs before the write transaction, so concurrent `insert.text` calls overlap their LLM calls and only the writes queue. `insert.py:236`.
- Versioning: relations carry `is_current`, `invalidated_at`, `revision`. `contradiction="supersede"` with `max_count` retires old facts. `as_of` and `known_at` read the past.
- CLI has `export snapshot` and `import snapshot` (JSONL, history included, restores into an empty namespace).
- Protocols: `LLMClient.generate(system, user, output)`, `Embedder.embed(texts)`, `Reranker.score(query, texts)`, `Provider` (all three), `Extractor.extract(document)`.
- `graph.run_cypher` runs raw Cypher verbatim, unscoped. SelfGraph never calls HydraDB `algo.*` procedures itself (grep found none).

### How `retrieve` builds its context (Source, `retrieval.py`)
- At most 6 passages (`_MAX_PASSAGES`), and passages may use at most 60% of the token budget (`_PASSAGE_BUDGET_PERCENT`).
- Passages behind the entities it reaches are re-scored by BM25 against the question; a passage with score 0 is dropped (`_collect_passages`, lines 1430 to 1436).
- Those are then fused by reciprocal rank fusion with the plain BM25 passage hits (`_fuse_passages`, line 1854).
- Inference: a second-hop paragraph that shares no words with the question is dropped. This matches the experiment below.
- Seeding scans every entity per query (`_scan_seeds`, `_seed_scores`). Entity embeddings are stored in the graph and scanned in full per query.

## 3. HydraDB (Source)

- Rust, object-store-native graph database; OpenCypher; Bolt; HTTP query API; ELv2 license; about 13k stars. Latest release v0.5.0 (2026-11-20). Use 0.5.0 or later: 0.4.x can overflow the stack on a normal write (issue 177). SelfGraph `HydraDBStore` needs 0.5.0 or newer.
- Image `ghcr.io/hydra-db/hydradb`. No release binaries on v0.5.0. Local dev recipe is in its README.
- HTTP: `POST /v1/graphs/{graph}/query` with a Bearer token, `X-Graph-Namespace` header, body `{cell_id, query, parameters}`. `GET /healthz` on 8443; `GET /readyz` and `/metrics` on 9090 (readyz returns 200 with an empty body). A wrong `cell_id` fails with an opaque HTTP 500.
- Write concurrency: HydraDB runs one write at a time across the whole database (a lease on a `_SgWriteLock` node, 10 s lease). Inserts are idempotent upserts keyed on deterministic ids; a failed batch can leave partial writes, and rerunning completes it. SelfGraph `docs/backends.md`, Concurrency section.
- SelfGraph stores relation versions as `RELATES` edges with an `is_current` flag, and entities as `Entity` nodes with a string `id`. `stores/hydradb.py`.
- Native algorithms: `algo.SPpaths`, `algo.SSpaths`, `algo.MSpaths`, `algo.degree`. `MSpaths` selects by a string property, needs value lists inlined as Cypher literals (list parameters are rejected), `maxLen` counts edges, pairs with no path are absent from the result, and a value that matches no node contributes nothing silently. Weights use `weightProp`, `costProp`, `maxCost`. It cannot filter on a boolean such as `is_current`. `USING-HYDRADB.md`.
- Limits: batch items 1024, page_size 4096.

## 4. Experiment: free SelfGraph tiers versus BM25 (Executed)

Setup: MuSiQue dev (dataset `dgslibisey/MuSiQue`), 30 answerable questions, 535 pooled paragraphs, 2 gold supporting paragraphs per question. SelfGraph from git main, SQLiteStore, regex extraction, no LLM, no embeddings. Retrieval only, not answer accuracy. Script: `scratchpad/exp/recall_exp.py`, output `run30b.txt`.

| Arm | Gold recall | All gold found | Avg context tokens |
|---|---|---|---|
| BM25, 1000-token budget | 0.600 | 0.233 | 956 |
| BM25, capped to match SelfGraph | 0.533 | 0.133 | 355 |
| SelfGraph bfs (default) | 0.533 | 0.133 | 425 |
| SelfGraph ppr / skip_hubs / lexical rerank / k=100 | 0.50 to 0.53 | 0.10 to 0.13 | about 420 |

Findings:
- At matched context size the free SelfGraph tiers equal BM25. N=30 is small; a few points are noise.
- SelfGraph returned about 420 tokens even with a 1000-token budget and k=100. A first comparison against 956-token BM25 was unfair to it. Compare arms at equal packed budget.
- Insert time grew with graph size: 4.8, 8.3, 13.4, 17.6, 22.7 seconds per 100 paragraphs (535 paragraphs in 76 s). A 100-question run (about 2,000 paragraphs) did not finish in 500 s. This is SQLiteStore with regex extraction; HydraDB and LLM extraction are untested.
- p50 query latency about 165 ms at 535 paragraphs versus about 0 for BM25.

## 5. Experiment: LLM extraction through Gemini (Executed, partial)

- With a 30-line custom `LLMClient` calling the Gemini REST API (litellm is blocked on this PC), SelfGraph produced typed facts, e.g. `album:green ALBUM_BY person:steve-hillage`, `person:steve-hillage CREATED album:motivation-radio`. 2 of 6 paragraphs completed.
- The run then hit HTTP 429 (too many requests) on 12 concurrent calls with the Gemini key. Concurrency control and a higher rate limit are required for roughly 2 calls per paragraph at corpus scale.
- Measured with a free fake LLM: 2.0 calls per paragraph, about 272 input tokens per call (characters divided by 4). Output tokens not measured.

## 6. Previous winners (Source, public READMEs and code; not run)

Repos read: Baton (Track 1 runner-up), Waypoint (Track 2 runner-up), DecisionGraph (bounty 2 winner, not a track winner). We found no public repo for Rewire (Track 1 winner) or PageFault (Track 2 winner). Their licenses were not checked; do not copy code.

- Baton (`opennookorg/baton`): routing issues to teams; learning curve on 2,000 Kubernetes issues; technique flags (`reweight`, `shortcuts`, `merging`, `splitting`, `gap_filling`) so each ablation is a config change; an in-memory mirror and saved snapshots; no-graph controls (flat lookup, naive Bayes) in `eval/no_graph.py`; McNemar paired test; p50/p95 latency; its own README says it ties the best plain-store classifier on a fixed test set and wins on the live stream; weighted `algo.MSpaths` with `weightProp: 'cost'`; one-minute launch video; no hosted version.
- Waypoint (`Aayu095/Waypoint`): tool-routing graph for agents; 329 tools cost 27,000 tokens preloaded; a load test showed 126 of 150 calls failing at 50 concurrent agents because bulk metadata pulls queued the single node past its 30 s timeout; fixed with a TTL snapshot cache and a lock; logs failed experiments in `results/PHASE*-LOG.md`; Docker path marked untested; pins HydraDB v0.4.0 and builds from source (about 10 GB).
- DecisionGraph (`0xNexuz/decisiongraph`): decision records with REPLACED_BY links; 128 records and 50 hand-written questions; its README states a strong plain Python dict store scores the same as the graph (78% vs 80%, no real difference); live on a free Render host; committed a 140 MB model file to the repo.
- Common pattern: all three hand-built a schema on HydraDB and did much of the graph logic in Python. None used SelfGraph (not required last round). All used self-built test sets rather than a public benchmark.

## 7. Benchmarks (Web, plus Source)

- MuSiQue: test answers are hidden behind a leaderboard; dev can be scored locally (Web). HF dataset card shows no license; the original repo license was not verified.
- LegalBench-RAG: 6,858 query-answer pairs over about 79M characters; a mini version has 776 questions. It scores character-span retrieval, not answer accuracy (Web).
- No public benchmark found for superseded or changing facts. No graph versus vector comparison found on FinanceBench or LegalBench-RAG.
- Literature (Web, mixed): graphs usually beat vector RAG on multi-hop (MuSiQue, 2Wiki) but margins vary by setup and one paper argues vector RAG is "almost enough"; vector RAG is competitive or better on single-hop; graph indexing costs far more; one cited study found GraphRAG worse on time-sensitive queries. GraphRAG-Bench (ICLR 2026, arXiv 2506.05690) studies when graphs help; not read in full.

## 8. Go-to-market anchors (Web, vendor sourced)

Legal AI pricing: Legora about $3,000 per seat per year list with a 10-seat minimum, enterprise $5,000 to $8,000 per seat (a competitor's estimate; Legora does not publish prices); contract-specific tools $50 to $500 per seat per month; mid-market contract platforms $18,000 to $120,000 per year; LegalOn from $3,500 per user per year. Market-size figures conflict between sources; treat as unverified. No data gathered for medical, finance or news buyers.

## 9. Environment (Executed)

- Windows 11, 15.4 GB RAM, RTX 3050 with 4 GB, Python 3.12, uv, Docker CLI 29.7.2.
- WSL fails to start (`CreateVm/E_ABORT`), so Docker Desktop cannot run and HydraDB could not be tested locally. The owner says this is short term.
- Windows Application Control blocks litellm's native DLL, so SelfGraph's built-in LLM path cannot load here. Workaround: custom `LLMClient` over REST.
- Gemini key works but rate-limits (HTTP 429). The owner has personal Azure OpenAI deployments (luna, mini-5.4, an embedding model); credentials not yet provided.

## 10. Not verified

- HydraDB itself: `MSpaths` on SelfGraph-written data, insert speed, query latency, concurrency.
- LLM extraction quality at scale; embedding seeds; spaCy tier; hybrid baselines; answer accuracy; cost per question.
- Rewire and PageFault designs; winners' licenses; MuSiQue license.
- Contents of the MuSiQue, 2Wiki and HotpotQA test labels beyond MuSiQue.
- Whether the HydraDB store directory is portable for the demo snapshot (we plan to use `export snapshot` instead).

## 11. Retrieval-only gate and spreading experiment (Executed, tune split, 50 questions, 1,000-token budget)

Gate with our own entity seeder (k=20 entity seeds, graph evidence placed first): all-gold dense 0.380, hybrid 0.200, graph 0.120, graph+dense 0.120, bm25 0.100, plain 0.060. The graph arm as built loses to dense.

Linkage check on the extracted graph (passages that share at least one entity): gold passage pairs 32.8 percent on tune and 31.2 percent on eval, against 6.6 and 7.6 percent for gold-versus-distractor pairs. The graph carries signal, but 2/3 of gold pairs are not linked. A public repo that uses a passage graph without an LLM reports the same figure on MuSiQue (32.4 percent) and also finds that 5 dense seeds work, 1 seed and 10 seeds do not, and that merging by score without gating hides the graph (maninbook/NeuroGraphDB README; read, not run).

Experiment (scratch script, not in repo): seed with the top n dense passages, expand to passages that share a non-hub entity, add lambda times seed similarity times the neighbour's own similarity to the question ("gate"), then pack. 24 settings tried on tune only. All-gold: dense alone 0.42; ungated expansion never beats 0.44; gated expansion 0.44 to 0.54 for 5 seeds (best 0.54 at lambda 0.6, hub cap 10, recall 0.752 vs 0.717). Small sample and many settings tried: the direction is credible, the size is not. The eval split has not been touched.

## 12. HydraDB Cypher lookups for the passage-entity link (Executed, local node, namespace `full`, via `SelfGraph.run_cypher`)

- SelfGraph stores the namespace as property `ns` and string ids as `sid` (`selfgraph/stores/hydradb.py`, `_sk`, `_same`). Raw Cypher is unscoped; without an `ns` filter a pid returned 198 Evidence rows across namespaces.
- `Evidence` nodes: `source_id` (our pid), `target_id` (entity or relation id). 72,591 in `full`; count(*) takes about 8 s.
- `source_id = '<pid>'` plus `NOT v.ns <> 'full'`: 34 to 37 ms. `source_id IN [5 pids]`: 8.4 to 8.8 s (scan). `target_id IN [4 ids]`: 12 to 16 ms. `Entity` by `sid`: 4 to 7 ms, returns `source_count`.
- Unsupported in HydraDB 0.5.0 OpenCypher: `RETURN v`, `count(v)`, map literals with list values, `{id: '<string>'}` (node id must be an integer).

## 13. DSGE on tune, graph read from HydraDB (Executed, 50 tune questions, 1,000-token budget, `proveit tune`)

Declared grid of 12 settings (`proveit.dsge.GRID`); graph link = SelfGraph `Evidence` mentions (source_id = pid, target_id = entity), read from HydraDB namespace `full` with one equality query per id. Dense alone: recall 0.702, all-gold 0.380. DSGE: 11 of 12 settings are at or above dense on all-gold (0.40 to 0.50); the ungated neighbours-first design scored 0.120. Chosen by the declared rule (max all-gold, ties to smaller values): seeds 5, lambda 0.6, hub cap 10, all-gold 0.500, recall 0.757. Full table: `bench/tune-grid.md`; frozen setting: `bench/frozen.json`.
Backend parity: HydraIndex and DictIndex returned identical pid lists on 50 of 50 tune questions. HydraDB retrieval p50 138 ms (dense alone 11 ms); worst single question 297 ms in an earlier run. The gain is 12 points on 50 questions after trying 12 settings: the paired confidence interval on the eval split decides whether it holds. Eval has not been read.

## 14. Final evaluation, run once (Executed, 150 eval questions, 1,000-token budget, reader = Azure deployment, `bench/report-eval-final-1.md`)

The setting was frozen from tune (`bench/frozen.json`: seeds 5, lambda 0.6, hub cap 10) before the eval split was read. Dense: EM 0.287, F1 0.428, all-gold 0.373. DSGE on HydraDB: EM 0.300, F1 0.425, all-gold 0.413. DSGE on dicts: EM 0.313, F1 0.440, all-gold 0.413. Paired vs dense: DSGE F1 -0.002 [-0.044, +0.039], all-gold +0.040 [-0.020, +0.100]. The tune gain (all-gold +0.12, F1 +0.065, tune report `bench/report-tune-reader-1.md`) did not hold on eval: the difference is not distinguishable from zero. The plain-dict control matches the HydraDB arm on accuracy. Hybrid (RRF of BM25 and dense) is worse than dense alone (all-gold -0.120, CI excludes zero). Not re-tuned after seeing eval.

## 15. Attempts to improve the graph arm on MuSiQue tune (Executed, tune split only, scratch scripts, eval not read)

- Gold-pair linkage by shared `Evidence` entity: 0.515 of 134 pairs (distractor pairs 0.128); passage-title mention adds 0.11. Of 65 unlinked pairs, fuzzy entity-name match would link 22.
- Lexical entity resolution (union-find over names, token-set Jaccard, blocked on tokens with document frequency at most 60): exact normalised-token match raised linkage to 0.649 but tune all-gold fell from 0.50 to 0.44 (hub cap 10) or 0.46 (hub cap 30); Jaccard 0.5 merged the graph into 16,634 clusters (linkage 1.0) and all-gold fell to 0.38. More links did not help; the extra links are mostly false.
- Weighting a neighbour by entity rarity 1/log(2+df), and requiring the neighbour to be in the dense top N: best 0.52 vs 0.50 (one question), the rest equal or worse. This is a plateau, not a gain; no further variants tried on MuSiQue.
- Conclusion: on MuSiQue with this extraction the graph arm adds about +0.12 tune and +0.04 eval all-gold (not significant). Next test is another benchmark, not more tuning of this one.

## 16. Benchmark and evaluation-harness research (Web, model-extracted page summaries where marked; power analysis Executed)

Published context (HippoRAG 2, arXiv 2502.14802, Llama-3.3-70B reader, 1,000 questions per dataset; table values verbatim from the page, HippoRAG 2 rows from a summary): QA F1 NV-Embed-v2 dense vs HippoRAG 2: MuSiQue 45.7 vs 48.6, 2Wiki 61.5 vs 71.0, HotpotQA 75.3 vs 75.5. Passage recall@5: MuSiQue 69.7 vs 74.7, 2Wiki 76.5 vs 90.4, HotpotQA 94.5 vs 96.3. So even the strongest published graph method gains about 3 F1 on MuSiQue and about 10 on 2Wiki; our +0 F1 on MuSiQue is inside what the field sees. Ablation (summary): query-to-triple linking about +12.5 average recall, passage nodes +6.1, LLM triple filter +0.7.
GraphRAG-Bench (arXiv 2506.05690, summary): vanilla RAG matches or beats graphs on simple fact retrieval; graphs help on complex reasoning and summarisation; average prompt tokens per method differ from 879 (vanilla RAG) and 1,008 (HippoRAG 2) to 38,707 (MS-GraphRAG local) and 331,375 (global). Our equal-token-budget comparison is stricter than most published ones.
Time-sensitive: Temporal GraphRAG / ECT-QA (arXiv 2510.13590, summary): 480 earnings-call documents (about 1.58M tokens), 1,005 specific and 100 abstract questions, data and code at github.com/hanjiale/Temporal-GraphRAG (licence not read). Correct ratio: naive vector RAG 0.385, GraphRAG 0.405, LightRAG 0.406, HippoRAG2 0.410, time-aware TG-RAG 0.599. Generic graph methods barely beat vector RAG on time-sensitive questions; only a time-aware graph does.
2WikiMultiHopQA (Executed: downloaded `dev.parquet` from the xanhho mirror, 30 MB, Apache-2.0 per the mirror and GitHub sidebar; the data licence is not stated separately): 12,576 dev questions with public labels; types compositional 5,236, comparison 3,040, bridge_comparison 2,751, inference 1,549; every question has 10 context paragraphs; 2 gold paragraphs (9,825 questions) or 4 (2,751 bridge_comparison); `evidences` holds explicit gold triples (2 to 6 per question); `context`, `supporting_facts` and `evidences` are JSON strings in the parquet. A random 200 questions give 1,426 unique paragraphs (MuSiQue: 3,304), so ingest is about 2.3 times cheaper. Test labels are hidden (organisers score by email), dev is the usual evaluation set.
MuSiQue licence: CC BY 4.0 per two secondary sources; the official repository page was not loaded; seed single-hop sources carry their own terms.
Power (Executed, SD of paired per-question differences on our 150 eval answers): F1 difference SD 0.26 to 0.27 for DSGE vs dense, 0.37 for hybrid; minimum detectable F1 difference at 80 percent power and 5 percent two-sided: 0.060 at n=150, 0.033 at n=500, 0.023 at n=1000. At n=150 we cannot detect a 3-point gain, which is the size the best published graph method gets on MuSiQue. Related work warns that questions sharing documents are not independent, so effective n is smaller.
Harness defects found by audit (not yet fixed): (1) per-arm retrieval latency includes the query embedding API call, which only the first arm to see a question pays, so the eval report's retr p50 is not comparable across arms (dense 1,286 ms vs dsge-dict 13 ms); fix: embed every question once before timing and report embedding latency separately, run latency with concurrency 1; (2) concurrency 4 inflates e2e latency; (3) EM/F1 only, no answer-support or LLM judge; F1 is the published convention; (4) no cross-benchmark config: `data.py` is MuSiQue-only.

## 17. 2Wiki plan, declared before any 2Wiki number exists

- Sample: 500 dev questions, seed 0, `proveit data2wiki` (questions with duplicate context titles dropped; 3,319 unique paragraphs; 403 two-gold and 97 four-gold questions). All are split `eval`; nothing is tuned on them.
- Arms: closed, bm25, dense, hybrid, dsge, dsge-dict, with the DSGE setting frozen from MuSiQue tune (`bench/frozen.json`: seeds 5, lambda 0.6, hub cap 10), same reader, same 1,000-token budget, one run.
- "Promising" (the condition for building a query-to-fact link, step 4) is defined now: DSGE beats dense on all-gold with a paired 95 percent interval that excludes zero, OR on F1 with an interval that excludes zero. Otherwise the query-to-fact link is not built and the result is reported as it is.
- Latency is measured with query embeddings prepared before timing (harness `prepare` hook), and a separate concurrency-1 pass for latency claims.

## 18. 2WikiMultiHopQA result, run once with the setting frozen on MuSiQue tune (Executed, 500 dev questions, 1,000-token budget, `bench/report-w2-eval-1.md`)

496 paired questions (4 excluded: Azure content-filter refusals on the reader prompt). Dense: EM 0.462, F1 0.528, all-gold 0.484. DSGE on HydraDB (namespace `w2`, 37,185 entities and 25,330 relations from 3,317 of 3,319 paragraphs): EM 0.528, F1 0.600, recall 0.827, all-gold 0.625. DSGE on dicts: F1 0.596, all-gold 0.625. Paired vs dense: DSGE F1 +0.072 [+0.039, +0.105], all-gold +0.141 [+0.109, +0.173], EM McNemar 54 vs 21 (p < 0.001). Hybrid is not better than dense (F1 -0.022 [-0.053, +0.009]). By hop (gold paragraphs): 2 gold, n=400: F1 0.492 dense vs 0.571 DSGE, all-gold 0.600 vs 0.762; 4 gold, n=96: F1 0.679 vs 0.721, all-gold 0.000 vs 0.052.
The plain-dict control again matches the HydraDB arm on accuracy (F1 0.596 vs 0.600). The graph's contribution on this benchmark is real but comes from the entity-linking data, not from HydraDB as a store; HydraDB adds the path read from the database and about 180 ms of retrieval latency (p50 190 ms vs 12.5 ms for dicts).
Latency fix verified: with query embeddings prepared before timing, dense retrieval p50 is 10 ms (it was 1,286 ms in the MuSiQue eval run, which included a live embedding call). All latency numbers here are from a run with concurrency 4; a concurrency-1 latency pass has not been run.
The declared "promising" rule from section 17 is met (F1 and all-gold intervals exclude zero), so the query-to-fact link is permitted. It has not been built. Any change to the arm needs a fresh sample, because these 500 questions have now been used once.

## 19. Stronger vector baseline `dense-2hop`, run once on both 2Wiki samples (Executed, pre-registered in `bench/prereg-baseline2.md`, reports `bench/report-b2-w2.md`, `bench/report-b2-w3.md`)

Dense retrieval, one reader-model call that writes a follow-up query from the top 5 passages, a second dense retrieval, rank fusion (k 60, depth 100), same packer, same reader. Nothing tuned. Spend $0.98 for both runs at $0.50/$2.00 per million tokens. Result: `dense-2hop` beats dense (F1 +0.042 [+0.001, +0.082] on w3, +0.072 [+0.033, +0.111] on w2) and ties the graph arm: DSGE minus `dense-2hop` F1 +0.030 [-0.007, +0.068] (w3) and -0.009 [-0.048, +0.030] (w2); all-gold +0.042 [-0.004, +0.086] and +0.008 [-0.030, +0.046]. The graph's edge over a vector index with a model step is therefore cost (0.00055 vs 0.00100 dollars per question) and time (end-to-end p50 about 1.7 s vs 4.6 to 4.7 s; live run at concurrency 4), not accuracy. Not tested: trained reranker, multi-round iterative retrieval, a tuned prompt.

## 20. Three readers, question-to-fact link, HydraDB parity (Executed, w3, 499 paired questions; `bench/prereg-link.md`, reports `bench/report-b3-*.md`, `bench/report-b4-w3.md`, `bench/report-b5-w3-hydra.md`)

Readers swapped on identical retrieval: DSGE minus dense F1 +0.071 [+0.039, +0.106] (gpt-5.4-mini), +0.066 [+0.037, +0.095] (gpt-4o-mini), +0.084 [+0.054, +0.116] (gpt-5.4-nano). DSGE minus `dense-2hop` F1 +0.030 [-0.007, +0.068], +0.082 [+0.040, +0.125], +0.038 [+0.000, +0.075]. With gpt-4o-mini the model step makes vector search worse than plain dense (F1 -0.017 [-0.060, +0.027]): the baseline's strength depends on the reader's query writing, the graph's does not. `gpt-5.6-luna` rejects temperature 0 and was dropped. Link (`fact`, k 3, tuned on w2: all-gold 0.632 vs 0.624): on w3 all-gold +0.050 [+0.004, +0.096] against `dense-2hop` but only +0.008 [+0.002, +0.016] over plain DSGE and F1 -0.003; not claimed. HydraDB vs dicts for the link arm: identical passages for 496 of 499 questions, retrieval p50 475 ms vs 46 ms at concurrency 1. A transport bug found on the way: `http.client.IncompleteRead` was not classified as a retriable transport error in `http_post_json`; fixed with a test. Spend $0.62 at ledger prices.

## 21. SelfGraph `check_answerable` as the live refusal gate (Executed; `bench/answerable-agreement.md`)

The live Q&A asks `check_answerable` whether `<project> <version>` exists before it answers, with the rules matcher as fallback. On 2,000 registry and made-up version questions it agrees with the rules on all but 12 cases, and those 12 are releases the rules refused wrongly. Raw `check_answerable` does not know series labels (`4.x` for `4.7.3`), so label matching stays ours. No model call, no spend.

## 22. Graph expansion on the follow-up query (Executed, w3, 499 paired questions; `bench/prereg-2hop.md`, `bench/report-b6-w3.md`)

Pooled per-type check: plain DSGE beats `dense-2hop` on comparison questions (all-gold +0.295) and loses on compositional ones (-0.097). `dsge-2hop` (variant B, chosen on w2 retrieval only: all-gold 0.702 vs 0.618 and 0.626) gives on w3 F1 0.600, all-gold 0.655 against 0.568 / 0.565 for `dense-2hop` and 0.598 / 0.607 for plain DSGE. Paired: F1 +0.031 [+0.001, +0.062] and all-gold +0.090 [+0.060, +0.122] over `dense-2hop`; F1 +0.001 [-0.036, +0.037] and all-gold +0.048 [+0.002, +0.094] over plain DSGE. The pre-registered rule needed the F1 lower bound above 0 against both; it failed against plain DSGE, so Part C (fresh sample) was not run. It loses on comparison questions (all-gold 0.581 vs 0.935). Spend $0.26.

## 23. Question-text router (Exploratory; `bench/prereg-router.md`, `bench/report-router.md`)

Rule `\b(or|both|same)\b` -> plain graph expansion, else `dsge-2hop`. w2 retrieval only: all-gold 0.740 vs 0.702 (`dsge-2hop`), 0.626, 0.618. w3 replay from stored answers: F1 0.638 vs 0.600, 0.598, 0.568; paired F1 +0.039 [+0.013, +0.065] over `dsge-2hop`, +0.040 [+0.015, +0.066] over plain graph expansion, +0.070 [+0.037, +0.103] over `dense-2hop`. Not a claim: the per-type split was read on both samples before the rule was fixed, so a fresh sample (about $5 to $7) is the confirmation. No spend.
