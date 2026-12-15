# Judging path: 60 seconds

HopGraph reads a dependency-upgrade pull request and says what it will break before CI runs. Every number below is replayable.

## 1. Click (30 seconds)

1. Open <https://hopgraph.onrender.com>. If the free host is asleep, wait up to 30 seconds.
2. Under "Check another dependency PR", paste `https://github.com/ral-facilities/datagateway/pull/1866` and press **Check**.
3. Expect (about 18 seconds): finding R1, `@eslint/js` is imported, undeclared and no longer resolved, with the path and a pull request comment you can copy. CI on that pull request failed with a missing module. The pull request is in the sealed test split, so it was never used for tuning.
4. Scroll to the case graph, press **Before** and **After**, and watch `@eslint/js` go from resolved to gone.

## 2. Read three numbers (20 seconds)

Sealed ESLint-10 test, 187 pull requests, gold labels taken from what CI did (not written by us):

| Method | Failures caught | Green PRs wrongly flagged |
|---|---|---|
| HopGraph rules (no model call) | 63.3% | 41.6% |
| Flag every major bump | 100% | 100% |
| Retrieval plus a model (keyword, embeddings) | 74.5%, 88.8% | 68.5%, 83.1% |

A model given the same registry facts as the detector scores the same as the detector. We do not claim otherwise.

## 3. Replay (10 seconds)

```
make verify-upgrade
```

No model key, no spend, about 6 seconds. It checks the committed predictions against the recorded bundle. Without `make`: `PYTHONPATH=. python -m bench.upgrade.bundle verify eslint bench/upgrade/data/eslint10-v3`.

## Where it loses or ties

Things that do not work yet (cold start, slow first minutes after a deploy, stale GitHub Pages copy, npm only): [Known issues](README.md#known-issues).


- A model given our extracted registry facts ties the rules. The value is the structured extraction, a cited path per finding and a check that costs no model call.
- The rules miss plugin crashes, config failures and lockfile failures (0 of 33 on the sealed test). A frozen TypeScript 6 transfer caught 1 of 10 failures.
- A second round on 70 pull requests from repositories nobody had collected: 20.0% of greens flagged, 72.0% precision, 51.4% recall. One package, small sample.
- On VersionQA-Software (documentation questions) a plain metadata filter with the same change records ties the graph at 0.826. On MultiHop-RAG the graph loses to dense retrieval.

Full numbers and protocol: [`bench/upgrade/RESULTS.md`](bench/upgrade/RESULTS.md), [`bench/upgrade/protocol.json`](bench/upgrade/protocol.json). No customers yet: see [`docs/GTM.md`](docs/GTM.md).

---

# Engineering benchmark and SelfGraph (added by the benchmark thread)

HopGraph builds graphs with **SelfGraph** and stores them in **HydraDB**, then measures them against vector RAG with the same text, reader model and token budget. Every number is rerun by a command and every tie or loss is listed with the wins.

## Engineering numbers

| Question | Answer | Check |
|---|---|---|
| Does a SelfGraph graph beat vector RAG on a public benchmark? | **Yes on 2WikiMultiHopQA.** Every needed source found for 62.5% of questions vs 48.4% (dense), F1 +0.063 [+0.032, +0.095]; replicated on 500 new questions (+0.071 [+0.039, +0.106]). Not on MuSiQue (tie) and not on MultiHop-RAG (loss). | `make eval`, [README](README.md#results-2wikimultihopqa-500-dev-questions-1000-token-context-run-once-frozen-setting) |
| Does it still win against a stronger vector baseline (one model-written follow-up query)? | **It depends on the reader.** Ahead for gpt-4o-mini (F1 +0.082 [+0.040, +0.125]); ahead on all-gold and borderline on F1 for gpt-5.4-nano (F1 +0.038 [+0.000, +0.075], all-gold +0.058 [+0.016, +0.100]); tied for gpt-5.4-mini (+0.030 [-0.007, +0.068]). At about 55% of the cost per question and about a third of the end-to-end time, because the graph makes no model call at query time. | `python scripts/answers_bundle.py verify bench/answers/b3-nano.json.gz data2wiki-c dense-2hop` |
| Can graph expansion and the follow-up query be combined? | **Partly.** On w3 the combined arm `dsge-2hop` finds all gold passages more often than either parent (all-gold +0.090 [+0.060, +0.122] vs `dense-2hop`, +0.048 [+0.002, +0.094] vs plain graph expansion) but ties plain graph expansion on F1 (+0.001 [-0.036, +0.037]), so we do not claim it is ahead of both. It loses on comparison questions. | `python scripts/answers_bundle.py verify bench/answers/b6-w3.json.gz data2wiki-c dense-2hop`, [`bench/prereg-2hop.md`](bench/prereg-2hop.md) |
| Does it help on real engineering work? | **Upgrade PRs: it cuts false alarms (41.6% vs 100% for "flag every major bump") but ties an LLM given the same facts.** VersionQA-Software (official test): 0.826 vs 0.636 for vector RAG, and a plain metadata filter also scores 0.826. | `make verify-upgrade` (6 s, offline), `make verify-vqs` |

## Where SelfGraph does the work

| SelfGraph feature | Used for | Status |
|---|---|---|
| `insert.text` with an LLM extractor | Entity and relation extraction over about 3,300 paragraphs per sample. Its Evidence rows (paragraph to entity) are the graph signal behind the 2Wiki gain. | Benchmark |
| `insert.facts`, `HydraDBStore` | Loads the version graph and the case graphs into HydraDB 0.5.0; the graph arm reads it with equality Cypher queries. Same passages as the in-memory copy on 496 of 499 questions for the link arm. | Benchmark and live Q&A |
| `insert.text(replace_source=True)`, `source_diff` | The "Compare two versions" panel; 39 of 39 version diffs matched in the spike. No model call. | Live |
| `insert.text(replace_source=True)`, `diff()` | Every live PR check writes the base then the head commit into one source and reads back the retired relations (about 1.5 s, embedded store). It names the dropped import but does not decide the verdict; the rules do. | Live PR check |
| `check_citations` | Flags cited sentences the cited passage does not support. | Live Q&A |
| Relation edges | Used as question-matchable facts in the link experiment (not a practical gain, reported). | Experiment |
| `selfgraph mcp --read-only` | SelfGraph's own MCP server run over our version graph: an agent (Claude Code, Cursor) lists its 10 tools and calls `check_answerable` (`nodejs 0.10.x` answerable, `nodejs 99.9.9` not_answerable). We wrote no server code. | `python scripts/mcp_smoke.py graph.sqlite` (needs `selfgraph[mcp]`) |
| `check_answerable` | Live Q&A refusal gate: a question naming a version the corpus lacks is refused when `check_answerable` says `not_answerable` (rules matcher is the fallback). Agrees with the old rules on all real labels and made-up versions; catches 12 releases the rules refused wrongly. | `python scripts/answerable_agreement.py`, `bench/answerable-agreement.md` |
| `as_of` | Not used. | n/a |

Problems we hit with SelfGraph and HydraDB, and how we worked round each: [`docs/SELFGRAPH-NOTES.md`](docs/SELFGRAPH-NOTES.md).

## What we did not win

- On VersionQA, a plain metadata filter with the same change records ties the graph (0.826 each, same passages on 706 of 706 questions). The gain is version scope plus change records, not the graph.
- On MuSiQue the graph ties dense; on MultiHop-RAG it loses (1.8% vs 5.1% all-gold).
- The graph adds latency in HydraDB: retrieval p50 about 160 ms to 475 ms one query at a time, against 10 to 50 ms in memory.
- On the upgrade benchmark the rules tie an LLM that is given the same extracted facts; the value is the extraction and a check that costs nothing and takes milliseconds.
- No customer or design partner yet ([go-to-market note](docs/GTM.md)).

## Live

[Review desk and proof page](https://hopgraph.onrender.com) (free tier, the first request can take about 30 seconds). Paste a public Renovate PR into "Check any public PR" to run the rules live.
