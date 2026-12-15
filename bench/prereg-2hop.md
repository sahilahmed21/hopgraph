# Pre-registration: graph expansion on top of the follow-up query (`dsge-2hop`)

Written before any run of the arm. Spend cap for the whole plan: $8 (ledger prices).

## Why

Pooled over w2 and w3 (n = 995 paired questions), DSGE minus `dense-2hop` by 2Wiki question type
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

## Results (w3, one run, 499 paired questions, $0.26; `bench/report-b6-w3.md`, `bench/answers/b6-w3.json.gz`)

Part A chose variant B on w2 (all-gold 0.702 vs 0.618 `dense-2hop` and 0.626 `dsge-dict`, `bench/tune-2hop.md`).

| w3 | F1 | all-gold | $/question |
|---|---|---|---|
| dense | 0.527 | 0.471 | 0.00055 |
| dense-2hop | 0.568 | 0.565 | 0.00100 |
| dsge-dict | 0.598 | 0.607 | 0.00055 |
| dsge-2hop | 0.600 | 0.655 | 0.00099 |

`dsge-2hop` minus `dense-2hop`: F1 +0.031 [+0.001, +0.062], all-gold +0.090 [+0.060, +0.122].
`dsge-2hop` minus `dsge-dict`: F1 +0.001 [-0.036, +0.037], all-gold +0.048 [+0.002, +0.094].

Rule outcome: the F1 lower bound is not above 0 against `dsge-dict`, so "ahead of both" is **not** claimed. The
all-gold lower bound is above 0 against both, so the claim is: it puts all the gold passages in the context more often
than either parent, at no gain in F1 over plain graph expansion, and at `dense-2hop`'s cost (about 1.8x `dsge-dict`).
Stop rule 2 applies: Part C (fresh sample) was not run.

Per type on w3 (exploratory, not the claim), F1 / all-gold:

| type | n | dense-2hop | dsge-dict | dsge-2hop |
|---|---|---|---|---|
| compositional | 207 | 0.443 / 0.720 | 0.434 / 0.628 | 0.509 / 0.894 |
| inference | 70 | 0.490 / 0.643 | 0.480 / 0.714 | 0.543 / 0.786 |
| comparison | 124 | 0.763 / 0.613 | 0.855 / 0.935 | 0.782 / 0.581 |
| bridge_comparison | 98 | 0.643 / 0.122 | 0.704 / 0.071 | 0.599 / 0.153 |

The combination fixes what each parent was bad at on compositional and inference questions, and loses what graph
expansion did well on comparison questions (all-gold 0.581 vs 0.935): the follow-up ranking dilutes the two named
entities. A router by question type would be the next step; it was not tried, because choosing it on w3 would be tuning
on the confirmation sample.
