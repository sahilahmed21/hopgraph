# Judging in five minutes

HopGraph builds graphs with **SelfGraph** and stores them in **HydraDB**, then measures them against vector RAG with the same text, reader model and token budget. Every number below is rerun by a command, and every tie or loss is listed with the wins.

## Three numbers

| Question | Answer | Check |
|---|---|---|
| Does a SelfGraph graph beat vector RAG on a public benchmark? | **Yes on 2WikiMultiHopQA.** Every needed source found for 62.5% of questions vs 48.4% (dense), F1 +0.063 [+0.032, +0.095]; replicated on 500 new questions (+0.071 [+0.039, +0.106]). Not on MuSiQue (tie) and not on MultiHop-RAG (loss). | `make eval`, [README](README.md#results-2wikimultihopqa-500-dev-questions-1000-token-context-run-once-frozen-setting) |
| Does it still win against a stronger vector baseline (one model-written follow-up query)? | **It depends on the reader.** Ahead for gpt-4o-mini (F1 +0.082 [+0.040, +0.125]) and gpt-5.4-nano (+0.038 [+0.000, +0.075]); tied for gpt-5.4-mini (+0.030 [-0.007, +0.068]). At about 55% of the cost per question and about a third of the end-to-end time, because the graph makes no model call at query time. | `python scripts/answers_bundle.py verify bench/answers/b3-nano.json.gz data2wiki-c dense-2hop` |
| Does it help on real engineering work? | **Upgrade PRs: it cuts false alarms (41.6% vs 100% for "flag every major bump") but ties an LLM given the same facts.** VersionQA-Software (official test): 0.826 vs 0.636 for vector RAG, and a plain metadata filter also scores 0.826. | `make verify-upgrade` (6 s, offline), `make verify-vqs` |

## Where SelfGraph does the work

| SelfGraph feature | Used for | Status |
|---|---|---|
| `insert.text` with an LLM extractor | Entity and relation extraction over about 3,300 paragraphs per sample. Its Evidence rows (paragraph to entity) are the graph signal behind the 2Wiki gain. | Benchmark |
| `insert.facts`, `HydraDBStore` | Loads the version graph and the case graphs into HydraDB 0.5.0; the graph arm reads it with equality Cypher queries. Same passages as the in-memory copy on 496 of 499 questions for the link arm. | Benchmark and live Q&A |
| `insert.text(replace_source=True)`, `source_diff` | The "Compare two versions" panel; 39 of 39 version diffs matched in the spike. No model call. | Live |
| `check_citations` | Flags cited sentences the cited passage does not support. | Live Q&A |
| Relation edges | Used as question-matchable facts in the link experiment (not a practical gain, reported). | Experiment |
| `as_of`, `check_answerable` | Not used. | n/a |

## What we did not win

- On VersionQA, a plain metadata filter with the same change records ties the graph (0.826 each, same passages on 706 of 706 questions). The gain is version scope plus change records, not the graph.
- On MuSiQue the graph ties dense; on MultiHop-RAG it loses (1.8% vs 5.1% all-gold).
- The graph adds latency in HydraDB: retrieval p50 about 160 ms to 475 ms one query at a time, against 10 to 50 ms in memory.
- On the upgrade benchmark the rules tie an LLM that is given the same extracted facts; the value is the extraction and a check that costs nothing and takes milliseconds.
- No customer or design partner yet ([go-to-market note](docs/GTM.md)).

## Live

[Review desk and proof page](https://hopgraph.onrender.com) (free tier, the first request can take about 30 seconds). Paste a public Renovate PR into "Check any public PR" to run the rules live.
