# Pre-registration: route each question to plain graph expansion or `dsge-2hop` (`dsge-route`)

Written before the router was scored on anything. No spend: every number below is replayed from stored answers or
computed from retrieval only.

## Why

On w3 (`bench/prereg-2hop.md`, per type) `dsge-2hop` wins on compositional and inference questions and plain graph
expansion (`dsge-dict`) wins on comparison questions. A question-text rule separates the types almost perfectly.

## Rule (fixed here, from reading w2 question text only; no gold label or answer is used at run time)

`dsge-route` answers with `dsge-dict` when the question matches `\b(or|both|same)\b` (case-insensitive), else with
`dsge-2hop` (variant B, `bench/frozen-2hop.json`). Check on the question text: the rule matches 208 of 211
comparison and bridge-comparison questions on w2 and none of the 289 compositional and inference ones; on w3
219 of 222 and 1 of 277.

## What is measured, and what counts

1. w2, retrieval only: all-gold of the routed retrieval vs `dense-2hop`, `dsge-dict`, `dsge-2hop`.
2. w3, replayed from `bench/answers/b6-w3.json.gz` (the routed arm's answer for a question is the stored answer of the
   arm it picks): paired F1 and all-gold vs `dense-2hop`, `dsge-dict`, `dsge-2hop`.

**Neither is the claim.** The per-type pattern was read on w2 and w3, so both are exploratory. The claim "ahead of both
parents" needs one run on a fresh sample (about $5-7, not run, needs approval), with the rule above unchanged. Until
then the router is reported as a hypothesis with exploratory numbers.
