# What we hit building on SelfGraph and HydraDB

Written for the walkthrough video and for the SelfGraph maintainers. Every row is something we observed while building HopGraph (Dec 13 to 15); the source is named in the last column. Nothing here has been filed upstream from this repository.

## Where SelfGraph does real work in HopGraph

| Feature | What it does for us |
|---|---|
| `insert.text` with an LLM extractor | Builds the 2WikiMultiHopQA graph (37,185 entities, 25,330 relations). Its Evidence rows (paragraph to entity) are the graph signal behind the multi-hop gain. |
| `insert.facts` into HydraDB | Loads the version graph and each case graph. The graph arm reads it with namespace-scoped equality queries. |
| `check_answerable` | The live Q&A refuses a question that names a version the corpus lacks (the response says `gate: "selfgraph"` or `"rules"`). |
| `insert.text(replace_source=True)` and `diff()` | Live PR check: the base commit, then the head commit, into one source; `diff()` lists the resolved packages the upgrade retired. Docs panel: section-level diffs, 39 of 39 matched our own comparison. |
| `check_citations` | Flags a cited sentence the cited passage does not support, with no model call. |

## Issues we faced and what we did

| Issue | Effect | What we did | Source |
|---|---|---|---|
| WSL would not start, so Docker and HydraDB could not run on the dev machine | No local HydraDB while it was down | Developed against SelfGraph's SQLite store (`results/graph.sqlite`), then loaded HydraDB | `docs/RESEARCH.md` |
| Windows Application Control blocked litellm's native DLL | SelfGraph's built-in LLM path would not load | A custom `LLMClient` over REST (Azure) | `docs/RESEARCH.md` |
| HydraDB 0.5.0 in local mode rejected every write after its first container restart (`PutMode::Update` not implemented by `LocalFileSystem`) | Silent failures per paragraph on any reload | Test one write before a load; load into a fresh container and volume, never retry in place | Dec 13 incident |
| Raw Cypher through `run_cypher` is not namespace-scoped; SelfGraph stores the namespace as property `ns` and ids as `sid` | One passage id returned 198 Evidence rows from other namespaces | Every query adds the `ns` filter, with a test on query strings and a parity test against the dict backend | `docs/ARCHITECTURE.md` |
| `IN` lists on `source_id` scanned the store (8.5 s); equality lookups took 35 ms | A question would have taken seconds | One equality query per id, run concurrently | `docs/ARCHITECTURE.md` |
| HydraDB runs one write at a time, with a 10 s write lease | `import_snapshot` of the 166k-row snapshot failed; `export_facts` took about 29 minutes | Restore by replaying cached extraction into HydraDB (18 minutes, no model cost) | `docs/ARCHITECTURE.md` |
| SelfGraph lowercases entity ids, and an id must start with the slug of its type | Package names such as `@eslint/js` came back changed | The original text is kept in the entity name and read from there | `proveit/upgrade/hydra_graph.py` |
| HydraDB 0.5.0 cannot delete or rewrite a namespace | Writing each live request would grow the store without bound | The live PR check uses SelfGraph's embedded SQLite store in a throwaway folder; HydraDB holds the benchmark and the recorded cases | `bench/upgrade/RESULTS.md` |
| The default 64 MiB cache with 8 parallel writes was killed on the 512 MiB host | The deployed Q&A would not boot | A 16 MiB cache and one source at a time: the load takes about 48 s; peak memory 407 MiB with the graph loaded | README |
| `source_diff` returns relation ids, and `relations.get` returns nothing for a retired one | The first version of the live diff could not say which package was retired | Read the relation objects from `diff("1970-01-01")` instead; the window is on when a write was made, not on `event_time` | probe on Dec 15 |
| `check_answerable` does not know that a series such as `4.x` covers `4.7.3` | Used alone it failed the 10 series cases we tested, so it cannot decide a version question by itself | Our own matcher maps the question's version to a label in the corpus; `check_answerable` then decides whether `<project> <label>` exists, with the rules as fallback if the graph is not loaded. The two agree on 637 real labels and 1,252 made-up ones; on 12 cases SelfGraph was right and the rules were wrong (`postgresql 14.0.0` when the corpus has `14.0`) | `bench/answerable-agreement.md` |
| `as_of` valid-time reads | Our two-commit model does not need them | Not used; stated as not used | README |

## What it costs, in numbers

- HydraDB retrieval p50 is 475 ms one query at a time, against 46 ms in memory. Same passages on 496 of 499 questions for the link arm.
- The live SelfGraph diff takes about 1.5 s on a 4,000-row case.
- A plain metadata filter ties the graph on VersionQA-Software (0.826 each). We say so in the README, `JUDGING.md` and the video.
