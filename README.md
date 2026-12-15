# HopGraph

**Know what to check before merging a dependency upgrade.** HopGraph reads a public npm upgrade PR, checks install and build risks against repo and registry facts, and prepares a review comment. The worked review opens on an actual Renovate PR and connects the changed version to the import that failed to load.

The review desk opens on the decisive finding. Select **See the import in the diff**, verify the pinned line, then copy the PR comment. A review link restores the finding and which items the reviewer included or marked unresolved.

[Judge path: 60 seconds](JUDGING.md) · [Worked ESLint case](bench/eslint-case/summary.json) · [Sealed upgrade benchmark](bench/upgrade/RESULTS.md) · [Reproduce](#reproduce) · [Live site](https://hopgraph.onrender.com) · [Known issues](#known-issues)

<a href="https://hopgraph.onrender.com"><img src="docs/img/hero.png" alt="HopGraph's pull-request comment for a Renovate ESLint 9 to 10 upgrade: the shared config imports @eslint/js, which ESLint 10 no longer installs" width="100%"></a>

## The worked case

Renovate's [ESLint 9.39.5 to 10.17.0 PR](https://github.com/tgmarinho/t3-stack-turbo/pull/815/files) on `t3-stack-turbo` breaks lint as opened. `tooling/eslint/base.js` imports `@eslint/js`, which `tooling/eslint/package.json` never declares. ESLint 9 pulled it in; ESLint 10 does not. Loading the config fails in `apps/nextjs` and `packages/api` (lint exits 2), and adding `@eslint/js ^10.0.1` restores both. The evidence is in [`bench/eslint-case/`](bench/eslint-case/). HopGraph surfaces the finding with its sources and copies it as a cited Markdown comment.

Those lint results came from local workspace runs. The showcase PR is separate from the sealed CI-scored comparison.

## Upgrade-impact results

On 187 matched ESLint upgrade PRs, the rules caught **63.3%** of failures and flagged **41.6%** of green PRs. Flagging every major bump caught **100%** of failures and flagged **100%** of greens. Both model baselines given the same extracted facts were statistically indistinguishable from the rules; model-plus-retrieval over the raw repository text flagged **68.5%** (keyword) and **83.1%** (embeddings) of green PRs. On a second round of 70 PRs from repositories never collected, the rules flagged **20.0%** of greens at **72.0%** precision against **62.9%** and **74.3%** false alarms for retrieval ([details](bench/upgrade/RESULTS.md)). The frozen TypeScript 6 transfer caught **1 of 10** failures.

The verdict comes from the rules on an in-memory graph. Every live check also writes the base and head commits into SelfGraph's embedded store with `replace_source=True` and reads the retired and added relations back from `diff()`; the page shows it and it names the dropped import. A separate SelfGraph/HydraDB check returned the same verdicts as the dict control on 21 cases. [Full results](bench/upgrade/RESULTS.md) · [Frozen protocol](bench/upgrade/protocol.json)

## Try it

| Do this | Where | What you see |
|---|---|---|
| Click through the real review | [`/#try`](https://hopgraph.onrender.com/#try) | Three findings from the ESLint PR, each with its source, a citation check, and a copyable PR comment |
| Review your own dependency file | [`/#deps`](https://hopgraph.onrender.com/#deps) | Paste `requirements.txt`, `package.json`, `Dockerfile` or `go.mod`; runs in your browser; unknown packages are marked *not covered* |
| Compare two versions of a doc | [`/#compare`](https://hopgraph.onrender.com/#compare) | Sections added, removed and changed, from SelfGraph's `source_diff`. No model call |
| Ask the docs | [`/#ask`](https://hopgraph.onrender.com/#ask) | Vector RAG next to version-scoped retrieval; it refuses versions the corpus does not hold |
| Check the numbers | [`/#proof`](https://hopgraph.onrender.com/#proof) | Every benchmark table, chart and limit, with a rerun command |

## How it works

```mermaid
flowchart LR
  A["Versioned docs<br/>882 versions, 17 projects"] --> B["SelfGraph<br/>insert.text, source_diff"]
  B --> C[("HydraDB<br/>version graph")]
  C --> D["Version-scoped retrieval"]
  D --> E["Cited answer or<br/>PR comment"]
  Q["Question or<br/>dependency file"] --> D
  E --> F["Check: do the citations<br/>belong to the version asked?"]
```

The benchmark graph arm reads HydraDB. On the live site, passages and vectors are in memory, but the version scope of every answer is read from HydraDB, which SelfGraph loads at boot; `/api/diff` also runs SelfGraph live. See the detail block below.

## What we measured

Same text, same reader model, same 1,000-token budget on both sides. Every number replays with `make eval`; the charts are drawn from the committed reports by `make charts`.

![Where the graph helps, ties and loses](docs/img/headline.svg)

![VersionQA-Software accuracy by question type](docs/img/vqs-by-type.svg)

| Benchmark | Vector RAG | HopGraph | Result |
|---|---|---|---|
| 2WikiMultiHopQA, every needed source found (500 dev) | 48.4% | 62.5% | +14.1 points, 95% CI +10.9 to +17.3; F1 +0.063 |
| VersionQA-Software, accuracy (706 test) | 0.636 | 0.826 | +0.190, 95% CI +0.112 to +0.272. **A plain metadata filter also scores 0.826** |
| MuSiQue, F1 (150 dev) | 0.428 | 0.442 | No gain (+0.014, CI crosses 0) |
| MultiHop-RAG, every needed source found (488) | 5.1% | 1.8% | The graph loses on news |

| Cost and latency, per question | Vector RAG | HopGraph |
|---|---|---|
| Reader cost on VersionQA | $0.00109 | $0.00108 |
| Retrieval, p50 | 128 ms | 1.8 s on HydraDB, 0.16 s from memory |
| One-time build | embeddings only | about $0.70 of change records, 4 minutes to load |

**Read this honestly.** On VersionQA the gain comes from version scope plus change records, not from the graph or HydraDB: a plain filter with the same change records gives the same passages on 706 of 706 questions, and it beats the graph on version listing (0.907 vs 0.869). The development gate was missed (+0.098) and waived in a dated amendment before the test split was read ([pre-registration](bench/prereg-vqs.md)). There is no customer or design partner yet; the [go-to-market note](docs/GTM.md) says what is and is not known.

<details>
<summary><b>Full detail: hosting, what we use from SelfGraph and HydraDB, every measured number</b></summary>

[Check an upgrade PR (live)](https://hopgraph.onrender.com/#review) · [Browse documentation cases](https://hopgraph.onrender.com/#library) · [Reproduce](#reproduce)

HopGraph helps engineers decide what to test before merging a dependency upgrade. The worked ESLint 9.39.5 → 10.17.0 review ties an upstream configuration change to two configs in a real Renovate PR. Inspect either finding, choose what to include, and copy a cited Markdown comment. The recorded review works with the backend offline.

Build the current workbench with the command in [Reproduce](#reproduce), including `--docs-case bench/case-docs-version.json` for the legacy Node.js replay. Open the built release at `?finding=lookup#eslint-review`. The worked review links to the [original Renovate PR](https://github.com/tgmarinho/t3-stack-turbo/pull/815/files).

**Check it in five minutes:** open the [site](https://hopgraph.onrender.com), paste a `requirements.txt`, `package.json`, `Dockerfile` or `go.mod` into [Review your dependency file](https://hopgraph.onrender.com/#deps) (runs in your browser; unknown packages and versions outside the corpus are marked *not covered*), pick any project and two versions (the list is generated from the stored change records, no model); open a recorded question and compare vector RAG, a plain metadata filter and HopGraph side by side; then read [`AGENTS.md`](AGENTS.md) for each claim and how to check it. CI replays the VersionQA test run offline from a release bundle.

**Hosting:** `render.yaml` and `deploy/render.Dockerfile` run the API on Render's free plan (it sleeps after 15 minutes idle and a keep-awake workflow pings it). It serves the page, `POST /api/diff`, `POST /api/ask` and health. **Live Q&A is version-scoped retrieval over a slice of 9,205 passages (Node.js, Go, Kubernetes, PyTorch, ROS 2, TensorRT-LLM). Passages and vectors are held in memory. The version scope is read from HydraDB:** at boot SelfGraph (`insert.facts`) loads the version graph (393 sources, 91 entities) into HydraDB 0.5.0 one source at a time with a 16 MiB cache, takes about 48 s, checks every project entity against the corpus, and only then switches scope reads to HydraDB (each answer's `scope.store` says `hydradb`, or `memory` before the load finishes or if a read fails; `/api/meta` shows `scope_store`). HydraDB returns the same rows as the in-memory copy, so it does not change which passages are retrieved: it is the arm `graph-dict`, which ties a plain metadata filter. The store is rebuilt at every boot because HydraDB 0.5.0 cannot write to a reused store. The reader and the embedding call are Azure models. `/api/diff` is the live SelfGraph feature: `insert.text(replace_source=True)` and `source_diff` on SelfGraph's embedded SQLite store, no model call. In a 512 MiB test of the whole container (HydraDB, the API and the slice) peak memory was 407 MiB with the graph loaded; an earlier attempt with the default 64 MiB cache and 8 parallel writes was killed for lack of memory. Uploads for `/api/diff` still use the embedded SQLite store.

**Your own docs:** with HydraDB running (`HYDRA_URI`, `PROVEIT_HYDRA_TOKEN`), `make try OLD=dir NEW=dir` compares two folders of markdown with the same file names and prints the sections added, removed and changed, plus SelfGraph's `source_diff` counts. No model call.

**What we use from SelfGraph and HydraDB:**

| Feature | Where | Status |
|---|---|---|
| `insert.facts` with Evidence rows into HydraDB | `proveit/vqs.py` (`load_graph`) | Used in the benchmark graph arm |
| `insert.text(facts=..., replace_source=True)` and `source_diff` | `proveit/versiondiff.py`, `POST /api/diff`, `scripts/sg_versions.py`, `bench/sgv-spike.md` | In the product: the "Compare your own two versions" panel runs it on SelfGraph's embedded SQLite store, no model call. Spike on Node.js docs: 39 of 39 version-to-version diffs match. Not used by the benchmark |
| `diff()` | same spike; `proveit/upgrade/sg_diff.py` | Called once, returns added and retired relations. In the live PR check: base and head commits go through `insert.text(replace_source=True)` on the embedded SQLite store (no server, no model call, about 1.5 s on a 4,000-row case), and `diff()` lists the resolved packages the upgrade retired. It does not decide the verdict; it is a second reading that names the same dropped import |
| `insert.facts` into HydraDB at boot, then scope reads | `proveit/vqs_live.py` (`attach_hydra`, `SwitchIndex`) | In the live Q&A: every answer's scope is read from HydraDB once the load is verified (`scope.store`) |
| `check_citations` | `proveit/app.py` | In the live Q&A: the reader is asked to cite passage numbers, and SelfGraph checks each cited sentence against its passages, with no model call. It flags terms the cited passage does not hold, including a project name that only the scope states |
| `check_answerable` | live Q&A refusal gate for unknown versions (measured: `bench/answerable-agreement.md`) | it judges whether named entities exist, so it is used only for the version-in-corpus check, not for content questions |
| Valid time (`as_of`) | not used | the corpus has no valid-time facts we load |

SelfGraph turns versioned docs and their changes into graph records in HydraDB. HopGraph uses those records to scope retrieval by project and version and surface supporting evidence. The recorded benchmark works at the version granularity of its corpus. The upgrade review checks exact release docs before making a recommendation.

The first pilot is for platform teams reviewing automated upgrades to shared tooling. Bring an upcoming public dependency PR and compare the cited review with your current process. We’ll look at reviewer time, citation accuracy, and which proposed checks your team keeps. [Request an upgrade pilot](https://github.com/sahilahmed21/hopgraph/issues/new?title=Upgrade%20review%20pilot)

**What we measured** (same text, same reader model, same 1,000-token context; every number replays offline with `make eval`):

- On 2WikiMultiHopQA the graph finds every needed source for **62.5%** of questions against **48.4%** for dense vector search (+14.1 points, 95% CI +10.9 to +17.3), and its answer F1 is higher by +0.063 (CI +0.032 to +0.095). A fresh pre-registered sample of 500 new questions gave the same picture.
- At **1,000 tokens the graph beats dense search given 3,000 tokens** (F1 +0.036), which costs about three times as much per question to read.
- On MuSiQue it does **not** beat dense search (F1 +0.014, CI crosses 0). Graph retrieval is also about 16 times slower than dense (about 160 ms against 10 ms, one query at a time), and it slows down under concurrent load (`bench/load.md`).
- **On VersionQA-Software (documentation across 882 versions of 17 projects, pre-registered; the official test split has 869 rows; a seeded 163-row dev holdout was set aside first, so 706 are scored), version scope plus change records beat vector RAG by +0.190 accuracy (0.826 vs 0.636, 95% CI +0.112 to +0.272).** Version-listing questions go from 0.14 to 0.87 and implicit "which version changed it" questions from 0.56 to 0.81. A plain metadata filter with the same change records ties the graph (0.826 each, same passages on 706 of 706 questions), so the gain comes from version scope plus change records, not from the graph or HydraDB; HydraDB retrieval is about 11 times slower (p50 1.8 s vs 0.16 s); content questions score slightly lower than plain vector search (0.87 vs 0.92). The development gate was missed (+0.098) and waived in a dated amendment before the test split was read. [Report](bench/report-vqs-test-1.md) · [Pre-registration and amendments](bench/prereg-vqs.md) · [Judge re-mark, 93.3% agreement](bench/remark-vqs.md)
- On MultiHop-RAG, complete evidence was **1.8% with graph versus 5.1% with dense** on 488 paired questions. [Report](bench/report-mh-eval-2.md)

**Does HydraDB matter?** HydraDB stores and serves the graph and returns the same rows as an in-memory copy (they agree on every question), so the accuracy gain comes from the graph data and the expansion algorithm, not from the database. What the database adds is one shared store that any process can query, with parity against the in-memory copy checked on every question. `POST /api/retrieve` lets any RAG stack ask for passages. On the public site it serves version-scoped retrieval over the VersionQA slice, with the scope read from HydraDB (passages and vectors are in memory); the local `proveit serve` build runs the 2Wiki graph expansion on HydraDB. We do not claim the database makes answers better than the same graph in memory.

Question: does a knowledge graph built by SelfGraph and stored in HydraDB answer multi-hop questions better than vector RAG over the same text, with the same reader LLM and the same token budget?

**Short answer for the multi-hop questions (the VersionQA result is above), measured on two benchmarks with one frozen setting, and replicated on a fresh pre-registered sample:** the graph arm (dense-seeded graph expansion, DSGE) beats a strong dense baseline clearly on **2WikiMultiHopQA** (F1 +0.063, 95% CI [+0.032, +0.095]; all-gold evidence +0.141, CI [+0.109, +0.173]; 496 paired questions) and **does not** beat it on **MuSiQue** (F1 +0.014, CI [-0.028, +0.058]; 150 questions). A plain-dict control running the same algorithm on the same extracted facts gets the same accuracy, so the gain comes from the entity-linking data; HydraDB adds the database read, the path and sources, and about 150 ms per question (p50, one query at a time). The DSGE setting was chosen on 50 MuSiQue tune questions and never tuned on 2Wiki.

</details>

## Results: 2WikiMultiHopQA (500 dev questions, 1,000-token context, run once, frozen setting)

![Share of questions where every needed source reached the reader: BM25 37.7%, hybrid 46.6%, dense 48.4%, graph 62.5%](docs/img/source-completeness.svg)
![Answer F1 and reader cost: dense at 1,000 tokens 0.527, dense at 3,000 tokens 0.564, graph at 1,000 tokens 0.598](docs/img/one-k-vs-three-k.svg)

| arm | EM | F1 | evidence recall | all-gold | $/question |
|---|---|---|---|---|---|
| closed book | 0.242 | 0.328 | 0.000 | 0.000 | 0.00004 |
| BM25 | 0.433 | 0.485 | 0.678 | 0.377 | 0.00054 |
| dense (strong baseline) | 0.460 | 0.528 | 0.750 | 0.484 | 0.00055 |
| hybrid | 0.448 | 0.506 | 0.742 | 0.466 | 0.00055 |
| **DSGE on HydraDB** | **0.520** | **0.591** | **0.827** | **0.625** | 0.00055 |
| DSGE, same graph in memory (check) | 0.520 | 0.591 | 0.827 | 0.625 | 0.00055 |

496 paired questions (4 excluded: content-filter refusals). Paired vs dense: DSGE F1 +0.063 [+0.032, +0.095], all-gold +0.141 [+0.109, +0.173], EM only-DSGE-correct 49 vs only-dense 19 (McNemar p < 0.001). Hybrid is not better than dense. Questions with 4 gold paragraphs stay hard for every arm (all-gold 0.000 dense, 0.052 DSGE). Retrieval latency, one query at a time (`bench/report-w2-latency-c1.md`, a replay at `--concurrency 1`, same accuracy): p50 dense 9.8 ms, DSGE on dicts 12.4 ms, DSGE on HydraDB 162 ms (p90 249 ms, p99 441 ms). At concurrency 4 the HydraDB p50 was 190 ms on the w2 graph and 618 ms on the fresh w3 container, so HydraDB latency grows under concurrent load. Accuracy is from `bench/report-w2-eval-1-replay.md`: run `w2-eval-1` rescored from the cache, which `make eval` reproduces exactly. The live report `bench/report-w2-eval-1.md` (latency and cost) shows slightly higher F1 (0.600) because of a harness bug, since fixed: when two arms sent the same prompt at the same moment, each was scored on its own reply but the cache kept one, so 18 of 2,480 answers did not replay.

## Pre-registered confirmation: 500 new 2Wiki questions

To check that the 2Wiki result is not a property of one sample, we wrote `bench/prereg-w2-confirm.md` (hypotheses, sample, arms, decision rule), committed and pushed it, then drew 500 new dev questions with no overlap and ran everything once. Nothing in the method changed.

| arm | context tokens | EM | F1 | all-gold | $/question |
|---|---|---|---|---|---|
| dense | 1,000 | 0.455 | 0.527 | 0.471 | 0.00055 |
| dense, 3x budget | 3,000 | 0.483 | 0.564 | 0.581 | 0.00154 |
| **DSGE on HydraDB** | 1,000 | **0.509** | **0.598** | **0.607** | 0.00055 |

- DSGE vs dense at equal tokens: F1 **+0.071** [+0.039, +0.106], all-gold **+0.136** [+0.104, +0.170], EM 54 vs 27 (p = 0.004). This replicates the first sample.
- DSGE at 1,000 tokens vs dense at 3,000: F1 **+0.036** [+0.005, +0.068]; all-gold +0.028 [-0.006, +0.062]. **Giving vector search three times the context, at about three times the reader cost, still does not reach the graph.**
- The in-memory copy of the graph returns the same passages and answers as HydraDB on every question again, so HydraDB serves the graph correctly.
- Reports: `bench/report-w3-eval-2.md`, `bench/report-w3-dense3k-1.md`, `bench/report-w3-h4.md`, `bench/mechanism-w3-eval-2.md`. One problem is recorded in the pre-registration (Amendment 2): the first HydraDB arm ran on an empty graph, because the local HydraDB volume had become read-only after a crash. It was rerun on a fresh volume from the same cached extraction.

## A stronger vector baseline: dense search plus one model-written follow-up query

Dense-only is a weak opponent for multi-hop questions, so we pre-registered a second one before running it ([`bench/prereg-baseline2.md`](bench/prereg-baseline2.md)): `dense-2hop` retrieves, asks the same reader model for one follow-up search query from the top 5 passages, retrieves again, and fuses the two rankings. Nothing in it was tuned. Both 2Wiki samples, same reader, same 1,000-token context, run once ([w2](bench/report-b2-w2.md), [w3](bench/report-b2-w3.md)).

| sample | arm | F1 | all-gold | $/question | retrieval p50 | end-to-end p50 |
|---|---|---|---|---|---|---|
| w3 (499) | dense | 0.527 | 0.471 | 0.00055 | 15 ms | 1.7 s |
| w3 | dense-2hop | 0.568 | 0.565 | 0.00100 | 3.0 s | 4.7 s |
| w3 | **graph (DSGE)** | **0.598** | **0.607** | 0.00055 | 19 ms | 1.7 s |
| w2 (496) | dense | 0.528 | 0.484 | 0.00055 | 14 ms | 1.7 s |
| w2 | dense-2hop | 0.600 | 0.617 | 0.00100 | 3.0 s | 4.6 s |
| w2 | **graph (DSGE)** | 0.591 | **0.625** | 0.00055 | 18 ms | 1.8 s |

- **The model step helps vector search a lot.** `dense-2hop` beats dense by F1 +0.042 [+0.001, +0.082] (w3) and +0.072 [+0.033, +0.111] (w2).
- **The graph's accuracy edge over it is not shown.** DSGE minus `dense-2hop`: F1 +0.030 [-0.007, +0.068] and all-gold +0.042 [-0.004, +0.086] on w3; F1 -0.009 [-0.048, +0.030] and all-gold +0.008 [-0.030, +0.046] on w2. Both intervals contain zero.
- **What the graph does win is price and time.** It reaches the second hop with no model call at query time: 0.00055 against 0.00100 dollars per question (the extra call nearly doubles it), and about 1.7 s against 4.6 to 4.7 s end to end. Retrieval is 15 to 20 ms in memory against 3 s with the model call. Latency is from a live run at concurrency 4 on Azure, so read it as an order of magnitude. Graph retrieval on HydraDB itself is 160 ms (see Honest limits).
- Cost uses the repository's assumed prices ($0.50 per million input and $2.00 per million output tokens). Graph build cost ($4.71 for 3,302 paragraphs) is not in these rows; the vector side has no build cost beyond embeddings.

### Three readers, same retrieval

Retrieval for `dense` and the graph arm does not depend on the reader, so the reader can be swapped and rerun on the same 499 w3 questions ([gpt-4o-mini](bench/report-b3-4omini.md), [gpt-5.4-nano](bench/report-b3-nano.md), and gpt-5.4-mini above). For `dense-2hop` the same reader also writes the follow-up query. Answer files are in [`bench/answers/`](bench/answers/) and `python scripts/answers_bundle.py verify bench/answers/b3-nano.json.gz data2wiki-c dense-2hop` re-scores them with no key.

| reader | dense F1 | dense-2hop F1 | graph F1 | graph minus dense | graph minus dense-2hop |
|---|---|---|---|---|---|
| gpt-5.4-mini | 0.527 | 0.568 | 0.598 | +0.071 [+0.039, +0.106] | +0.030 [-0.007, +0.068] |
| gpt-4o-mini | 0.473 | 0.456 | 0.539 | +0.066 [+0.037, +0.095] | **+0.082 [+0.040, +0.125]** |
| gpt-5.4-nano | 0.396 | 0.443 | 0.480 | **+0.084 [+0.054, +0.116]** | +0.038 [+0.000, +0.075] |

The graph beats dense under all three readers. Against the model-assisted baseline it is clearly ahead for gpt-4o-mini, ahead on all-gold and borderline on F1 for gpt-5.4-nano (F1 lower bound +0.000), and tied for the strongest reader, because a weaker model writes worse follow-up queries and the graph does not depend on one. Prices for the two extra readers are assumptions, so cost is comparable only inside one reader (the graph arm is about 55% of `dense-2hop` each time). `gpt-5.6-luna` could not be used: it rejects temperature 0, which every arm sets.

### A question-to-graph link: tried, not a practical gain

We pre-registered a link that matches the question to SelfGraph relation facts and seeds the expansion with the passages that mention them ([`bench/prereg-link.md`](bench/prereg-link.md)). It was tuned on w2 only, then run once on w3. It meets the written rule against `dense-2hop` on all-gold (+0.050 [+0.004, +0.096]) by a lower bound of 0.004, but it adds 4 questions of 499 over plain graph expansion and nothing on F1 (-0.003), so we do not claim it. Same arm on HydraDB: identical passages for 496 of 499 questions, retrieval p50 475 ms against 46 ms on dicts, one query at a time ([report](bench/report-b5-w3-hydra.md)).

### Graph expansion on top of the follow-up query: more gold evidence, no F1 gain over the graph

Per question type, plain graph expansion beats `dense-2hop` on comparison questions (all-gold +0.295 pooled, n=237) and loses on compositional ones (-0.097 [-0.142, -0.051], n=431), where the model-written follow-up finds the unnamed bridge entity. So we pre-registered a combined arm ([`bench/prereg-2hop.md`](bench/prereg-2hop.md)): graph expansion run on both the question and the follow-up, then rank fusion. Variant chosen on w2 (retrieval only), confirmed once on w3 ([report](bench/report-b6-w3.md)):

| w3, gpt-5.4-mini, 499 questions | F1 | all-gold | $/question |
|---|---|---|---|
| dense-2hop | 0.568 | 0.565 | 0.00100 |
| dsge-dict (graph) | 0.598 | 0.607 | 0.00055 |
| dsge-2hop (both) | 0.600 | 0.655 | 0.00099 |

Against `dense-2hop`: F1 +0.031 [+0.001, +0.062], all-gold +0.090 [+0.060, +0.122]. Against plain graph expansion: F1 +0.001 [-0.036, +0.037] (a tie), all-gold +0.048 [+0.002, +0.094]. Our pre-registered rule needed the F1 interval above zero against both, so we do **not** claim it is ahead of both; it finds all the gold passages more often, and costs about twice as much as plain graph expansion. It loses on comparison questions (all-gold 0.581 vs 0.935 for plain graph expansion). The fresh-sample confirmation was not run because the stop rule was not met.

### A question-text router: exploratory, not yet a claim

The two graph arms win on different questions, and a rule on the question text alone (`\b(or|both|same)\b`: two named things compared go to plain graph expansion, the rest to `dsge-2hop`) separates them almost perfectly (219 of 222 comparison questions on w3, 1 of 277 others). The rule was fixed in [`bench/prereg-router.md`](bench/prereg-router.md) before it was scored, from reading w2 questions only; no gold label or answer is used. Scored for free, from retrieval on w2 and from the stored answers on w3 ([report](bench/report-router.md)):

| | w2 all-gold (retrieval only) | w3 F1 | w3 all-gold |
|---|---|---|---|
| dense-2hop | 0.618 | 0.568 | 0.565 |
| dsge-dict (graph) | 0.626 | 0.598 | 0.607 |
| dsge-2hop | 0.702 | 0.600 | 0.655 |
| **dsge-route** | **0.740** | **0.638** | **0.725** |

On w3, routed minus `dsge-dict`: F1 +0.040 [+0.015, +0.066]; minus `dsge-2hop`: F1 +0.039 [+0.013, +0.065]; minus `dense-2hop`: F1 +0.070 [+0.037, +0.103]. **This is not our claim.** We had already read the per-type results on w2 and w3 before fixing the rule, so both samples are exploratory. The claim needs one run on a fresh sample with the rule unchanged (about $5 to $7, not run).

## Why the graph helps on 2Wiki and not on MuSiQue

`scripts/mechanism.py` compares, question by question, the passages each arm packed (`bench/mechanism-w2-eval-1.md`, `bench/mechanism-eval-final-2.md`).

- **2Wiki:** DSGE packed 107 needed paragraphs that dense did not (in 105 questions) and dropped 18. All-gold flipped up in 73 questions and down in 3. 33 of its 49 exact-match wins had one of those added paragraphs. Vector search ranked the added paragraphs at median **33** (25th percentile 12, 75th percentile 70, max 434), and 39 of them sat beyond rank 50. A 1,000-token budget holds about 10 paragraphs, so a vector index would have to read 3 to 7 times deeper to reach them. The graph reaches them because the paragraph shares an entity with a passage the question did match.
- **MuSiQue:** the paragraphs DSGE added were already near the budget edge (median dense rank 11.5, max 41), and gains about equal losses (22 added, 19 lost; all-gold up 14, down 8). There is little deep evidence to recover, so there is no accuracy gain.
- **By 2Wiki question type:** the gain is in compositional questions (n=224: all-gold 0.433 to 0.679, EM 0.228 to 0.353) and inference questions (n=63: all-gold 0.556 to 0.746). Comparison questions name both entities, so vector search already finds both paragraphs (all-gold 0.956), and DSGE is slightly worse there (EM 0.841 to 0.814). This was found after the run and is not used to route questions: that would be tuning on the evaluation set.

## Results: MuSiQue (150 held-out dev questions, 1,000-token context, run once with the frozen setting)

| arm | EM | F1 | evidence recall | all-gold | $/question |
|---|---|---|---|---|---|
| closed book | 0.067 | 0.178 | 0.000 | 0.000 | 0.00004 |
| BM25 | 0.127 | 0.232 | 0.500 | 0.167 | 0.00050 |
| dense (strong baseline) | 0.287 | 0.428 | 0.670 | 0.373 | 0.00051 |
| hybrid (BM25 + dense, RRF) | 0.267 | 0.373 | 0.606 | 0.253 | 0.00051 |
| **DSGE on HydraDB** | 0.313 | 0.442 | 0.683 | 0.413 | 0.00051 |
| DSGE, same graph in memory (check) | 0.313 | 0.442 | 0.683 | 0.413 | 0.00051 |

Paired against dense (95% bootstrap CI): DSGE F1 +0.014 [-0.028, +0.058]; DSGE all-gold +0.040 [-0.020, +0.100]; EM 7 vs 3 (p = 0.344). Hybrid is worse than dense (F1 -0.055, all-gold -0.120 [-0.187, -0.053]). Full table with McNemar tests and the per-hop split: `bench/report-eval-final-2.md` (same method as `eval-final-1`, rerun after the single-flight fix so it replays exactly; 2 new reader calls, $0.001).

Reading the table:
- The graph arm does not beat a strong dense baseline here. The in-memory copy of the graph matches HydraDB exactly, as on 2Wiki.
- On the 4-hop questions all arms are near zero all-gold; extracted entities link only about a third of gold passage pairs (`docs/RESEARCH.md` section 11).
- Tuning data (50 questions, 12 declared settings): DSGE all-gold 0.500 vs dense 0.380, F1 0.581 vs 0.516. Most of that did not carry over, which is the usual cost of choosing a setting on a small split. The setting was frozen in `bench/frozen.json` before the eval split was read and eval was run once.
- Latency: the MuSiQue eval report's "retr p50" column mixes a live query-embedding call into whichever arm ran first (dense 1,286 ms), so do not compare arms from it. That was fixed afterwards (query embeddings are prepared before timing); the 2Wiki report has comparable numbers.
- Cost is dominated by the reader context (about 990 tokens per question) and is identical across arms. Ingest cost: $4.71 for 3,302 paragraphs at assumed Azure prices (2.64M input and 1.69M output tokens). Prices in the tables are assumptions (`PROVEIT_PRICES`), not our Azure rates.

## Upgrade-impact benchmark: will this dependency-bump PR fail CI?

A separate, outcome-scored test. For Renovate "update dependency X to vN" PRs, the detector joins repo facts (imports, lockfile, Node pin, install settings) with registry facts (peer and engine ranges) in a case graph and flags what would fail the install or build. The gold label is the real CI result, read from check runs and failed-job logs by code the detector never imports. The protocol and code hashes were fixed before the test split was scored.

On 187 sealed test PRs (ESLint 10): the detector's false-positive rate is 0.42 against 1.00 for "flag every major bump" (difference -0.58, interval -0.69 to -0.48), and its precision is 0.63 against 0.52 (+0.10, interval +0.04 to +0.17). **It does not beat an LLM that reads the migration notes: precision 0.63 against 0.63, intervals overlap zero.** Where it differs is the reason: among the red PRs it flags, its finding names the failure class in the CI log 74% of the time, against 20% to 38% for the LLM arms (exploratory, added after scoring). It catches peer-range, engine and undeclared-import failures, and misses plugin crashes, config changes and lint-rule failures. On a second package (TypeScript 6, frozen detector) it stays quiet (false-positive rate 0.04) but finds 1 of 10 red PRs, so it does not transfer for recall.

The case graph is also written to HydraDB through SelfGraph and read back: 21 cases, 0 mismatches against the dict control, one observed behaviour (SelfGraph lowercases entity ids, handled by storing the original text in the entity name). Paste a public PR URL into the page's "Check any public PR" box to run the same rules live (dict backend, one check at a time). Full numbers, limits and amendments: [bench/upgrade/RESULTS.md](bench/upgrade/RESULTS.md). Replay offline with `make verify-upgrade`.

## What is built

- `proveit/gateway`: every model call goes through one gateway with a content-addressed cache, ledger, spend cap, retry with backoff, and replay mode. Replay makes reruns free and deterministic.
- `proveit/ingest.py`: SelfGraph `insert.text` over 3,304 de-duplicated MuSiQue paragraphs with an LLM extractor; graph restored into HydraDB by replaying cached extraction.
- `proveit/retrievers.py`, `pack.py`: BM25, dense, hybrid, closed-book; one shared token-budget packer for all arms.
- `proveit/dsge.py`: DSGE. Top 5 dense passages are seeds; their SelfGraph `Evidence` entity mentions are read from HydraDB (one equality query per id, namespace-scoped); passages sharing an entity are boosted by seed similarity times their own similarity to the question. `lam = 0` equals dense. `HydraIndex` (HydraDB) and `DictIndex` (plain dicts) run the same algorithm on the same rows.
- `proveit/harness.py`, `metrics.py`, `report.py`: EM/F1, evidence recall, all-gold, paired bootstrap CIs, exact McNemar, per-hop split, latency and cost per question. An error in any arm excludes the question from every arm.
- `proveit/app.py`: demo API and page, dense RAG and DSGE side by side with path and sources.
- The earlier entity-seeded, graph-first design is kept as a measured failure (all-gold 0.120 vs dense 0.380 on tune); see `docs/RESEARCH.md`.

## Use it in your RAG stack

`proveit serve` exposes the graph retrieval as JSON, so you can keep your own reader model. Locally, `POST /api/retrieve` runs the frozen method (5 dense seeds, graph expansion on HydraDB, 1,000-token pack) and returns the passages and why each was picked. It makes no reader call; the only model call is the query embedding.

```python
import requests
r = requests.post("http://127.0.0.1:8077/api/retrieve", json={"question": "Where was the father of Dionysius Vossius born?"}).json()
context = "\n\n".join(p["text"] for p in r["passages"])          # feed this to your own model
for p in r["passages"]:
    print(p["title"], "<-", p["why"])                              # "graph: seed ... -person:gerardus-vossius-> ..." or "dense"
print(r["chain"]["paths"][0])                                      # HydraDB algo.MSpaths: Dionysius Vossius -CHILD_OF-> Gerardus Vossius
```


## Reproduce

**Replay the upgrade-impact scores offline:** `make verify-upgrade` (about 6 seconds, no network, no key; recomputes rules, labels and scores from the committed 6.3 MB bundle and fails if any prediction differs).

**Redraw the charts:** `make charts` rebuilds `docs/img/*.svg` from the committed reports (no model call).

**Fastest check, no key and no spend:** `make verify-vqs` (needs `gh`, Python 3.12 and `pip install -e .[dev]`). It downloads the `replay-vqs-v1` bundle (about 216 MB), verifies its SHA-256 and the dataset manifest, replays the VersionQA test run from recorded model calls for every arm except HydraDB, and fails if any arm's accuracy differs from `bench/report-vqs-test-1.md`. CI runs the same replay on every push.

The public workbench uses a separate, provider-free build. With the completed canonical replay database and pinned 2Wiki data present, build into a new directory:

```sh
python -m proveit.demo_release --db results/replay.sqlite --out site/recorded-release
```

Pass `--previous` with the prior Pages checkout when staging a deployment. This retains the prior shell’s assets for browsers with a cached page. The build verifies the data and reviewed case outcomes before producing a publishable directory. Recorded source links open the original articles. Live model credentials, raw passages and provider caches stay out of the artifact.

For a live deployment, expose `GET /readyz` through the intended public TLS proxy and verify it from the Pages origin. Pass `--live-api` when building only after verifying the graph survives a restart, CORS works on the browser’s origin, and a provider-enforced spending boundary is in place. The local ledger threshold counts known settled spend and can be crossed by in-flight work. The browser leaves the recorded cases available during live failures and does not retry a paid request automatically.

Needs Python 3.12 and HydraDB 0.5.0 (`docker compose -f deploy/docker-compose.yml up -d`, token in `deploy/token.txt`).

```
pip install -e .[dev]
make test
make data N_EVAL=150      # downloads MuSiQue dev, fixed seed 0, 50 tune + 150 eval
python -m proveit data2wiki --n 500   # 2Wiki dev sample (needs pip install -e .[data])
# graph: replay cached extraction into HydraDB (free) or run `proveit ingest` live with your keys
make eval READER=azure:<deployment> EMBEDDER=azure:<embedding deployment> RUN_ID=main
```

`make eval` replays from `cache/` (no provider calls, a cache miss is an error); `FRESH=1 make eval ...` calls the providers. Provider env: `PROVEIT_AZURE_ENDPOINT`, `PROVEIT_AZURE_API_KEY`, `PROVEIT_AZURE_API_VERSION`, `PROVEIT_HYDRA_TOKEN`. `make tune` reruns the declared 12-setting grid on the tune split and rewrites `bench/frozen.json`.

**Verified on a clean machine by CI** (`.github/workflows/ci.yml`, every push): it downloads release `replay-v2` (105 MB: the cache entries every reported run uses, and the Evidence snapshots), checks SHA256, rebuilds both benchmark samples from the public datasets and checks their hashes against the committed manifests, replays every arm except the HydraDB one offline, and fails if any EM, F1, recall or all-gold number differs from `bench/report-w2-eval-1-replay.md`, `bench/report-eval-final-2.md`, `bench/report-w3-eval-2.md` or `bench/report-w3-dense3k-1.md`. The HydraDB arm needs the database volume; its answers are identical to the plain-dict control's in both reports, because both indexes return the same rows.

Not verified: the Docker deployment (`deploy/docker-compose.prod.yml`) and the HydraDB arm in CI. We tried to load the graph into a fresh HydraDB in CI, could not finish it in time, and dropped that job. The HydraDB arm was checked locally: its answers equal the in-memory copy's on every question in both samples.

## Known issues

Things that do not work, or work less well than the rest of this page suggests, as of 15 December 2026.

- **Cold start.** The live site is on Render's free plan. After idle time the first request can take about 30 seconds, and the keep-awake workflow does not always prevent it.
- **Slow first minutes after a deploy.** HydraDB takes about 3.5 minutes to load the version graph after a restart. Until then `/api/meta` shows `scope_store.state: "loading"` and answers report `scope read from memory` instead of HydraDB. The retrieved passages are the same.
- **A live upgrade check takes 18 to 35 seconds.** It fetches the repository and registry facts from GitHub and npm; a busy or rate-limited GitHub can make it slower or fail. It handles public npm repositories only (no pip, Go or Cargo upgrade checks).
- **What the upgrade check misses.** Plugin crashes, config failures and lockfile failures (0 of 33 on the sealed test), and TypeScript 6 transfer (1 of 10 failures caught). When it cannot tell, it says "cannot determine".
- **The live Q&A covers six projects** (Node.js, Go, Kubernetes, PyTorch, ROS 2, TensorRT-LLM) and 9,205 passages. Other versions or projects are refused. Passages and vectors are held in memory; only the version scope is read from HydraDB.
- **The recorded GitHub Pages copy is stale.** `sahilahmed21.github.io/hopgraph` is a static export from before the live checks, the Engineering section and the architecture section. Use the Render site.
- **One harmless 404.** The page requests `config.json`, which exists only in the static export. On the live server it returns 404 and the page falls back to its own origin.
- **No `/api/status` endpoint.** Use `/api/meta`, `/healthz` or `/readyz`.
- **`make` is not available on Windows.** The Makefile targets are plain Python commands; run the command shown in the target instead.
- **HydraDB 0.5.0 cannot write to a reused store**, so the graph is rebuilt on every boot. More in [`docs/SELFGRAPH-NOTES.md`](docs/SELFGRAPH-NOTES.md).
- **`make eval` replay needs the 105 MB `replay-v2` release**; a missing cache entry is an error rather than a silent fresh call.

## Honest limits

- **Scope.** 2Wiki and MuSiQue are general Wikipedia questions, not an industry's documents. The industry result is VersionQA-Software (software documentation).
- **2Wiki questions are templated from Wikidata.** Family and date relations are structured by construction, which favours a graph. Treat the 2Wiki gain as evidence for relation-style multi-hop questions, not for all text.
- **The gain is modest.** F1 +0.063 over a dense baseline with the same reader and token budget. Against a vector index that spends one extra model call on a follow-up query, the graph's accuracy gain depends on the reader: not significant with gpt-5.4-mini, significant with gpt-4o-mini and (on all-gold, borderline on F1) gpt-5.4-nano (section above); its edge on every reader is cost and latency. We did not test a trained reranker or multi-round iterative retrieval, and we did not tune the dense baseline (hybrid was no better than dense in our runs).
- **By-question-type results are post hoc.** The bridge and family-wording slices (`bench/by-type-w2.md`, `bench/by-type-w3.md`) were chosen after seeing the data. They point the same way on both samples, but the family-wording F1 gain on the fresh sample has a CI that crosses 0. Comparison questions are slightly worse with the graph. On 4-hop questions BM25 has the best F1 (0.783 vs DSGE 0.700) and every arm is near zero on all-gold.
- **Latency.** Graph retrieval on HydraDB is much slower than dense (p50 about 160 ms one at a time vs about 10 ms; 0.7 s at 4 in flight, 3.2 s at 16 in flight on one node, `bench/load.md`). The reader call dominates end to end.
- **Cost.** Per-question reader cost is equal at equal context. The "one third" comparison is a 1,000-token graph context against a 3,000-token dense context. Building the graph costs extra once: $4.71 for 3,302 paragraphs at assumed Azure prices (dense indexing is embeddings only).
- **Coverage.** The extracted graph holds 77% of the 233 gold family links in the w2 sample (76% on w3) and 44% of non-family links; date links are 8 to 13%. Entity merging can attach a wrong relative to a person.
- **Versions are modelled as document versions plus change records.** SelfGraph's own valid-time and `replace_source` versioning is not used yet.
- **Readers.** The main runs use one reader (gpt-5.4-mini); the three-reader check covers the w3 sample only, and the two extra readers' prices are assumptions. MuSiQue has 150 evaluation questions, so a 3-point gain cannot be detected there (minimum detectable F1 difference about 0.06); 2Wiki has 500.
- **Replay.** `make eval` replays cached model calls, so it needs the `replay-v2` release and spends nothing; `FRESH=1` needs your own provider keys and will not reproduce byte for byte, because LLM extraction is not deterministic.
- **Content filter.** Two paragraphs per benchmark were refused during extraction and 4 questions during answering.
- **Licence.** MuSiQue test labels are hidden, so we hold out part of the dev set. MuSiQue's licence is unconfirmed.
- **Public demo.** The recorded cases are included in the site artifact. A separately enabled live deployment uses request admission and a ledger spend threshold.
- A graph arm can only help where extracted entities link the gold passages (about one third of pairs on MuSiQue).

## More

- `docs/GTM.md`: buyer, cited problem evidence, price anchor, what is live and what is not.
- `docs/RESEARCH.md`, `docs/ARCHITECTURE.md`: experiments and design.
- Demo: `proveit serve` (HydraDB) or `proveit serve --snapshot results/w2-snapshot.jsonl` (plain-dict graph, no database); the page source is `proveit/web/`, and `proveit/web/theme.css` holds every colour, font and radius.

## Licence

MIT (see `LICENSE`).
