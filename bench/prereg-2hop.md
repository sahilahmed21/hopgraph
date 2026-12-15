# Pre-registration: graph expansion on top of the follow-up query (`dsge-2hop`)

Written before any run of the arm. Spend cap for the whole plan: $8 (ledger prices).

## Why

Pooled over w2 and w3 (n = 931 paired questions with no error), DSGE minus `dense-2hop` by 2Wiki question type
(scored from `bench/answers/b2-w2.json.gz` and `b2-w3.json.gz`, exploratory, after seeing the data):

| Type | n | F1 | all-gold |
|---|---|---|---|
| comparison | 237 | +0.090 [+0.039, +0.141] | +0.295 [+0.236, +0.354] |
| compositional | 431 | -0.029 [-0.065, +0.006] | -0.097 [-0.142, -0.051] |
| bridge_comparison | 194 | +0.026 [-0.052, +0.108] | -0.041 [-0.093, +0.010] |
| inference | 133 | -0.025 [-0.092, +0.045] | +0.038 [-0.023, +0.098] |

The two methods fail on different questions: the follow-up query finds the unnamed bridge entity, graph expansion
finds the second named entity. Hypothesis: using both beats each alone.

## Arm

`dsge-2hop` uses the `dense-2hop` follow-up query unchanged (same prompt, same reader, same top-5 passages shown), so
the extra model call is billed and timed the same way. Two variants, both with every parameter already fixed
(DSGE: `bench/frozen.json`; RRF k = 60, depth 100, as in `dense-2hop`):

- **A:** reciprocal rank fusion of three rankings: dense(question), dense(follow-up), DSGE(question).
- **B:** reciprocal rank fusion of two rankings: DSGE(question) and DSGE(follow-up), each expanding from the top-5
  of its own query.

Same packer and token budget (1,000) as every other arm.

## Part A: choose the variant on w2, retrieval only (no reader call beyond the cached follow-up)

Metric: all-gold at 1,000 tokens over the 500 w2 eval questions. Rule: the higher all-gold wins; a tie goes to A.
Stop rule 1: the chosen variant must beat BOTH `dense-2hop` and `dsge-dict` in all-gold on w2. If not, the arm is
not run on w3 and the result is reported as a negative.

## Part B: confirm once on w3

One run, gpt-5.4-mini, arms `dense`, `dense-2hop`, `dsge-dict`, `dsge-2hop`, 500 questions, `--mode live`.
Primary: paired F1 of `dsge-2hop` minus each of `dense-2hop` and `dsge-dict`. Secondary: all-gold.
Claim "ahead of both" only if the lower bound of the 95% paired bootstrap interval is above 0 for F1 against both.
If only all-gold passes, report it as that, not as a win. If neither, report it as tied or behind.
Stop rule 2: if Part B does not meet the F1 rule against both, Part C is not run.

## Part C: fresh sample, once

A new 500-question 2Wiki sample (seed 2, namespace w4) built only after Part B passes, same arms, same reader, one
run. The fresh sample is the confirmation; w2 and w3 results are reported but are not the claim. Estimated spend:
extraction about $5, readers about $2.

## Reporting

All results go in `bench/report-*.md` with per-type tables, whatever the outcome. Answers are exported as bundles and
rescored with `scripts/answers_bundle.py`. Nothing here is tuned on w3 or w4.
