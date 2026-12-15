# Pre-registration: question-to-fact link, and a multi-reader replay

Committed and pushed before any code for the link exists and before any w3 call of the new arm. Whatever it shows is reported. The stop rules below are binding.

## Why

`dense-2hop` (one model-written follow-up query) ties the graph arm on accuracy: pooled over both 2Wiki samples (995 questions), DSGE minus `dense-2hop` is F1 +0.011 [-0.016, +0.037] and all-gold +0.025 [-0.004, +0.055]. The graph's measured edge over it is cost and latency. This round tests one change that could add accuracy, and checks the result with more than one reader.

## Part A: the link (`DSGEFact`)

DSGE today seeds graph expansion only from the top 5 dense passages. `DSGEFact` also seeds it from the graph itself: the question is embedded and matched against short texts built from the extracted graph, and passages that mention the matched items are added as candidates. No new extraction, no new model call at query time (the question embedding already exists).

- Items matched (`unit`): `entity` = the entity name; `fact` = "subject-name PREDICATE object-name" for each predicate edge, with underscores in the predicate replaced by spaces. Both are built from the SelfGraph snapshot of the sample (`results/w2-snapshot.jsonl`). Item texts are embedded once with the same embedder (`azure:text-embedding-3-small`).
- Candidate passages of a matched item: the passages that mention its entities, with the same hub cap as DSGE (10).
- Score: unchanged gated expansion. A candidate p gets boost = (question-to-item cosine) x (p's own cosine to the question), exactly like a seed boost, and the larger boost wins; final score = dense cosine + 0.6 x boost; the packer, budget (1,000), seeds (5) and hub cap (10) are the frozen DSGE values. A passage's own dense similarity is part of every boost, so nothing enters the context on the link alone.
- Declared grid, no other setting is tried: `unit` in {entity, fact} x `k` (matched items) in {3, 5, 10, 20} = 8 settings. `k = 0` is plain DSGE.
- Selection: tune split is the whole `w2` sample (500 questions, retrieval only, no reader call), metric all-gold at 1,000 tokens, rule = max all-gold, ties to smaller `k`, then `entity` before `fact`. `w2` is therefore tuned-on for this arm and is not evidence for it.
- **Stop rule 1:** if the selected setting's all-gold on `w2` is not above plain DSGE's, the link is not run on `w3`. The negative result is reported and nothing more is spent on it.
- Confirmation: one run on `w3` (about 499 paired questions), arms `dense`, `dsge-dict`, `dense-2hop`, `dsge-fact` (frozen setting), reader `azure:gpt-5.4-mini-assistant-dev`, run once.
- Hypotheses on `w3`: H8 (primary): `dsge-fact` minus `dense-2hop`, paired 95% bootstrap interval, F1 and all-gold; supported only if the lower bound is above 0 for at least one of them. H9: `dsge-fact` minus `dsge-dict`, same rule. Both reported either way.
- **Stop rule 2:** a fresh sealed sample (extraction about $4.7) is not drawn unless the `w3` lower bound for H8 on all-gold is at least -0.01 and the point estimate is positive. It is not part of this round otherwise.
- The new arm runs on the dict index. No HydraDB claim is made for it.

## Part B: more than one reader

- Readers: `azure:gpt-4o-mini-assistant-dev` and `azure:gpt-5.4-nano-achira-dev` (both probed and answering). Prices are assumptions ($0.15 / $0.60 and $0.10 / $0.40 per million input / output tokens), so costs are comparable between arms of one reader, not across readers.
- Sample `w3`, arms `dense`, `dsge-dict`, `dense-2hop`, plus `dsge-fact` if Part A reaches `w3`. Same embedder, packer, 1,000-token budget. For `dense-2hop` the follow-up call uses the same reader as the answer.
- H10: DSGE minus dense, paired 95% interval on F1 and all-gold under each reader. H11 (reported, no direction): DSGE minus `dense-2hop` under each reader.
- Caps: `--cap-usd 0.6` per reader run.

## Limits stated now

- `w3` was scored for `dense`, `dsge` and `dense-2hop` before this plan was written; only the new arm's configuration is unseen, and it is selected on `w2` alone.
- A positive result needs an interval lower bound above 0 on n of about 500, which detects a difference of about 0.033 F1. A smaller true gain will not show.
- The item texts come from LLM extraction and carry its errors; the link can attach a passage through a wrong entity merge.
- Not tested: trained reranker, multi-round iterative retrieval, a model-written query for graph seeding, a tuned prompt.
- Official hidden-label test splits are not attempted. Scaling our measured extraction rate ($4.71 for 3,302 paragraphs) to the 2Wiki test corpus suggests roughly $90 to $140; that is an estimate, not a measurement.

## Budget

Part A: embeddings of about 60k short texts (cents) and about $0.3 for the `w3` reader calls of one new arm. Part B: about $1 for both readers at the assumed prices. Hard caps per run as above.

## Results (added after the runs; the text above was not changed)

- **Tuning on w2** (`bench/tune-link.md`): selected `fact`, k = 3; all-gold 0.632 against plain DSGE 0.624 (4 questions of 500). Stop rule 1 passed by that margin, so the confirmation ran.
- **Part A, one run on w3** (`bench/report-b4-w3.md`, 499 paired, spend $0.10): `dsge-fact` minus `dense-2hop` F1 +0.027 [-0.010, +0.065], all-gold +0.050 [+0.004, +0.096]. By the rule written above (lower bound above 0 on at least one metric) H8 is met on all-gold. The margin is a lower bound of +0.004, two metrics were tested, and plain DSGE alone already scores +0.042 [-0.004, +0.086] on the same comparison. H9: `dsge-fact` minus `dsge-dict` F1 -0.003 [-0.018, +0.011], all-gold +0.008 [+0.002, +0.016], i.e. the link adds 4 questions of 499 and nothing on F1. Reading: the link is not a practical improvement and is not claimed as one. Stop rule 2 (fresh sample) did not trigger: the lower bound on all-gold is above -0.01 but the effect is too small to justify $5.
- **Part B** (readers on w3, `bench/report-b3-*.md`, `bench/report-b2-w3.md`): DSGE minus dense F1 is +0.071 [+0.039, +0.106] (gpt-5.4-mini), +0.066 [+0.037, +0.095] (gpt-4o-mini), +0.084 [+0.054, +0.116] (gpt-5.4-nano). DSGE minus `dense-2hop` F1 is +0.030 [-0.007, +0.068], +0.082 [+0.040, +0.125], +0.038 [+0.000, +0.075]. `gpt-5.6-luna-achira-dev` was dropped: it rejects temperature 0, which the harness sets for every arm, so every call failed (spend $0).
- **HydraDB** (`bench/report-b5-w3-hydra.md`, concurrency 1): the link arm on HydraDB returned the same passages as on dicts for 496 of 499 questions and the same accuracy to three decimals; retrieval p50 475 ms against 46 ms.
- Spend this round at ledger prices: readers $0.51, link run $0.10, embeddings of graph items a few cents.
