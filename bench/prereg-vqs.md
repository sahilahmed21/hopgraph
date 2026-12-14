# Pre-registration: VersionQA-Software

Written Dec 14 2026 (commit 00eba0c, 15:09 IST), before any model call on this benchmark. Changes after this point are listed as dated amendments at the end, with the reason. The run happens once per split and its result is reported whatever it shows.

## Why this benchmark

The hackathon brief asks for a graph that can say "which fact stopped being true". VersionQA-Software (VersionRAG/VersionQA-Software, EACL 2027 Findings) is a public benchmark of questions over versioned software documentation and changelogs, with an official `test` split of 869 rows, gold answers and a pinned revision (`6b76a11a2337597adf555c2d953a0432b0d17634`). Documents: 882 versions of 65 document families from 17 projects (about 4.8M tokens). Questions: six types, three of them version-sensitive.

Published context (VersionRAG paper, Table 1 and text): naive RAG 34 to 58% overall, a graph-free metadata filter 85.5% against 86.1% for the graph without its change layer (mini reader), the full system 84 to 94%. So most of the gain over naive RAG is version awareness, which does not need a graph. The graph's own claim is the change layer on explicit and implicit change questions. We test exactly that.

## Data and split

- `proveit data-vqs --n-dev 150 --seed 0`; hashes in `data_vqs/manifest.json`, copied to `bench/vqs-manifest.json` before any run.
- 869 rows, **628 distinct question texts**; the Version Listing type has 145 rows but only 19 distinct texts. Repeated texts share a `group` id and stay in one split.
- The dataset ships only a `test` split. We hold out a seeded, type-stratified `dev` slice (about 150 rows, whole groups) for choosing settings; the rest is `test`. The organizer allowed seeded splits for benchmarks without a development split. Settings are chosen on `dev` only.
- Gold answers are model-written and corpus-checked. The authors' audit of 120 golds found 2 wrong (1.7% overall, 3.3% on software). Differences narrower than that are not read as established.

## Systems

Same chunks, same header (project, document, version) on every chunk, same reader prompt, same reader, same context budget (1,500 tokens counted as characters/4) for every arm.

| arm | what it does |
|---|---|
| `closed` | no retrieval (reference) |
| `naive` | dense retrieval over every version's chunks, no version awareness |
| `hybrid` | BM25 and dense, reciprocal rank fusion, no version awareness |
| `vfilter` | `hybrid` restricted to the project (and version) the question names, parsed by fixed rules; identical text in several versions is collapsed and labelled with all its versions. The strongest non-graph baseline without change text |
| `vfilter-diff` | `vfilter` plus a change record (a short statement of what changed between two consecutive versions, written once from the diff) indexed as ordinary text. The strongest non-graph baseline: it gets the change layer without a graph |
| `graph` | SelfGraph on HydraDB. Projects, document families, versions and chunks as nodes; version order, membership and change records as edges, read back by Cypher to scope the search and to list versions. Same change records as `vfilter-diff` |
| `graph-dict` | the same graph read from an in-memory copy of the exact rows (control; it must match `graph`) |

The question parser uses only the question text and the corpus's project and version names. It never sees the question type, the gold answer or the answers of any run.

Change records come from one LLM call per batch of diff hunks of consecutive versions of the same document family, with the extraction prompt frozen before the dev run. Release-note families need no diff: each version's notes are its own change text.

## Reader, embedder, judge

- Reader and change-record writer: `azure:gpt-5.4-mini-assistant-dev`. Embedder: `azure:text-embedding-3-small`.
- Judge: the same deployment with a frozen binary prompt that sees the question, gold and answer, not the arm. Yes/No questions are also checked by code. **Limit:** the judge is the reader's model, so a systematic judge bias cannot be ruled out; no second-family judge is available to us. A stratified random sample of 120 answers is marked again by a second pass with the prompt order reversed and the agreement is reported.

## Gate (dev only, before the test run)

Run `naive`, `vfilter`, `vfilter-diff` and `graph` on `dev`. Go to the test run only if the harness is sound (no errors, `graph` equals `graph-dict`) and `graph` beats `naive` on `dev` accuracy by at least 0.20. If the gate fails, the test run is not made, the dev result is reported as a negative result, and spend stops. The gate does not look at the comparison with `vfilter-diff`, so passing it does not depend on the result that decides the headline.

## Hypotheses and decision rule (test split)

All CIs are paired bootstrap, 10,000 resamples, **resampling whole `group`s** (repeats are not independent). Primary unit: accuracy per row on all `test` rows. Also reported: accuracy per distinct question text.

- H1: `graph` accuracy minus `naive` accuracy is above 0. Confirmed if the CI lower bound is above 0.
- H2 (the one that matters): `graph` minus `vfilter-diff` on the change types (Change Retrieval explicit and implicit) is above 0. Confirmed only if the CI lower bound is above 0. If the interval contains 0, the README says the graph did not beat a non-graph system with the same change text.
- H3: `graph` and `graph-dict` retrieve identical context on every question.
- Descriptive, no direction predicted: all arms per type; overall; accuracy per distinct text; cost per question; retrieval and end-to-end latency p50 and p95; the one-time build cost of the graph and of the change records.

Questions with reader or judge errors are dropped from pairing in every arm and counted.

## Budget (new spend for this benchmark; total new spend for everything today is capped at $10)

Estimates: change records about $1.5, embeddings about $0.2, `dev` runs about $1.2, `test` run about $5.5 with the judge. Hard caps per stage: change records 2.5, dev 1.5, test 6.5. `scripts/spend.py` sums the ledger; the runner stops at the stage cap and at a total of $9. A stage that hits its cap is reported as incomplete, not rescued with more money.

## Known limits, stated now

- Only 628 distinct question texts back the 869 rows; Version Listing is 19 distinct texts. We report both counts.
- 45 repeated texts carry more than one gold phrasing.
- Model-written gold; one reader; one judge model; one run; seeded dev/test split of an official test split.
- The version parser is rules over project and version names found in the corpus. A question it cannot place falls back to `hybrid` for the filtered arms.
- The graph is expected to tie `vfilter-diff`. A tie is a result.

## Amendment 1 (Dec 14, commit b0524ac, 15:11 IST, before any model call): H2 was vacuous

1. The first version of the header gave a wrong clock time (15:20); it is corrected to the commit time of `00eba0c`.
2. `graph` and `vfilter-diff` use the same retrieval rule: scope to the project and version the question names, rank inside that scope, add the change records. The only difference is where the scope comes from: the graph reads it from HydraDB entities (project, document, version) and their provenance, `vfilter-diff` from a metadata table. With one rule over two stores, H2 (`graph` minus `vfilter-diff` on change questions above 0) can only come out as a tie, so it tests nothing. It is withdrawn.
3. Replaced by: **H2'** the change layer, measured without a graph: `vfilter-diff` minus `vfilter` on the two change types, paired group bootstrap, confirmed if the CI lower bound is above 0. **H3'**: `graph` retrieves the same context as `graph-dict` and as `vfilter-diff` on at least 99% of questions, reported with the list of differences. This is the fidelity check that the HydraDB store holds the structure the rule needs.
4. What this means for the claim, stated now: if H1 and H3' hold, the graph's accuracy advantage is over unstructured RAG (`naive`, `hybrid`), and equal to a hand-built metadata filter with change records. What the graph adds is that the version, document and change structure lives in HydraDB with provenance, so every answer can show its path (project, document, version, change record) and a new version can be added without rebuilding an index. Neither is an accuracy claim, and the README says so.

## Amendment 2 (Dec 14, commit time, before any graph-arm model call): the graph stores sources per document version

1. Facts: change records were written (`data_vqs/changes.jsonl`: 6,484 diff hunks in 1,225 batches, 21 batches whose reply was not a valid JSON list and are dropped, 5,123 records, $0.70). The dev run of the non-graph arms started before this amendment. No graph-arm answer exists yet.
2. HydraDB 0.5.0 runs a full vertex scan on every write. Loading one source per chunk (29,070 sources) ran at about 2 sources/s and fell towards 0.5/s as the graph grew, so it could not finish in the time left. A first attempt that also wrote `HAS_RELEASE` edges ran at 0.3 entities/s; those edges are no longer written, and no arm ever read them.
3. Change: the graph holds one source per document version (882) and one per distinct change record (4,998 distinct ids among 5,123 records, because identical sentences for the same pair merge; 5,880 sources in all). Each source points at its project, document and version entities (a change record at both its old and its new version). The scope read from HydraDB is a set of source ids; a document-version source is expanded to its chunks by the corpus listing, which is a structural fact of the corpus, not a retrieval choice. The control `graph-dict` and the metadata-table arms use the identical rule, so H3' still tests the store.
4. No retrieval rule, parser, prompt, reader, judge, split or budget changes. The graph arm's retrieved chunks are expected to equal those of `vfilter-diff`; this is what H3' checks.

## Amendment 3 (Dec 14, commit time, before any test row is read): gate G1 is waived, openly

1. Dev result, non-graph arms (`vqs-dev-1`, 163 rows, 120 groups, report `bench/report-vqs-dev-1.md`): `naive` 0.626, `vfilter` 0.699, `vfilter-diff` 0.724, `graph-dict` 0.718. `graph-dict` minus `naive` is +0.092 [-0.016, +0.231]. The graph arm on HydraDB has not been run yet; its load was still in progress.
2. Gate G1 required graph minus naive of at least +0.20 on dev. It fails as written. The naive baseline scores far above the 34-58% the paper reports for naive RAG on this benchmark, so the room for a gain is smaller than we assumed in the prereg.
3. Decision (made by the project owner, who was shown the numbers): run the test split anyway. Reason: dev has 163 rows and its interval is wide; the test split is the official benchmark and the claim must come from it. Nothing about any arm, parser, prompt, budget or the split changes. The test run happens once. Whatever it shows is reported, including a tie or a loss against `naive`.
4. The dev result is reported in the README next to the test result, with the gate miss stated.

## Amendment 4 (Dec 14, commit time, before any graph-arm model call): change records are stored per change set

1. The Amendment 2 load (5,880 sources) stalled at about 6,900 evidence rows: HydraDB 0.5.0 scans the whole vertex set on every write, the rate fell from 11 rows/s to about 0.2/s, and connections went defunct. It could not finish.
2. The graph now stores one source per document version (882) and one per change set, i.e. the change records between two versions of one document (191), 1,073 sources and 3,410 entity links in all. A change set is expanded to its change-record ids by the corpus listing, exactly as a document-version source is expanded to its chunks. The scope rule, parser, retrieval, prompts, reader, judge, split and budget are unchanged, and `graph-dict` and the metadata arms use the same rule.
3. No graph-arm answer exists yet. The non-graph arms of the test run (`vqs-test-1`) are unaffected.

## Results (recorded as registered; test run `vqs-test-1`, 706 rows, 508 groups, one pass)

Report: `bench/report-vqs-test-1.md`. Dev report: `bench/report-vqs-dev-1.md`. Gate G1 was missed on dev (+0.098 [-0.008, +0.236]) and waived in Amendment 3 before any test row was read.

- **H1 confirmed:** graph minus naive +0.190 [+0.112, +0.272] (0.826 vs 0.636). hybrid minus naive +0.023 [-0.025, +0.079].
- **H2' confirmed:** vfilter-diff minus vfilter on the two change types +0.087 [+0.039, +0.139].
- **H3 / H3' confirmed:** graph (HydraDB) retrieves the same passages as graph-dict and as vfilter-diff on 706 of 706 questions; accuracy is identical (0.826).
- **The graph is not better than the filter.** graph = vfilter-diff = graph-dict = 0.826; vfilter 0.810. The gain over unstructured RAG comes from version scope plus change records.
- **Losses:** Content Retrieval and Content Retrieval Complex are lower in the scoped arms than in naive (0.871/0.687 vs 0.919/0.739). Hybrid beats naive by a margin that includes 0.
- **Latency:** graph retrieval p50 1,772 ms (p95 2,819) vs 162 ms for graph-dict; end-to-end p50 3,718 vs 2,081 ms.
- **Run notes:** the graph-dict control rows first written under the Amendment 2 load were replaced by a rerun under the Amendment 4 code (old rows kept in a side table); one naive row failed with `database is locked` and was retried. 21 of 1,225 change-record batches were unparseable. No arm, prompt or split was changed after seeing results. Judge is the reader's model (same family), with a code check for yes/no gold; the 120-answer re-mark has not been run.

**Update 2026-12-15 (no arm, prompt or split changed):** the run note above says the 120-answer re-mark had not been run. It has since been run: `bench/remark-vqs.md`, 112 of 120 answers agree (93.3%).
