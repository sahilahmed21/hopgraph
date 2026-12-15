# Pre-registration: a stronger vector baseline for 2WikiMultiHopQA

Committed and pushed before the arm below has ever run on any question. Whatever it shows is reported.

## Why

Our headline result (DSGE beats dense retrieval on 2Wiki, two samples of 500) uses a dense-only baseline. The README admits it: "We did not add a reranker arm or tune the dense baseline." A fair-RAG judge can fairly ask whether a vector index with one extra LLM step would close the gap. Graph expansion reaches the second hop with no model call at query time. This run measures whether that is true, and what the vector side pays to do it with a model.

## The arm: `dense-2hop`

Defined in `proveit/retrievers.py` (`Dense2Hop`). Every parameter is fixed here, none was tuned on any question.

1. Dense retrieval of the question (same index and embedder as `dense`).
2. One reader-model call at temperature 0 sees the question and the text of the top 5 passages and writes one follow-up search query (system prompt in `Dense2Hop.SYSTEM`; first line of the reply is the query).
3. Dense retrieval of that query.
4. Reciprocal rank fusion (k = 60, top 100 of each list, as in `hybrid`) of the two rankings, packed to the same 1,000-token budget by the same packer.
5. The same reader answers with the same prompt.

The extra call's cost is added to the arm's cost per question (`Context.extra_usd`) and its time is inside the arm's retrieval latency. The follow-up query embedding is billed at embedding prices that are negligible (about 20 tokens) and is not added.

## Samples and runs

- `w2` : 500 dev questions, seed 0 (`data2wiki`, namespace `w2`).
- `w3` : 500 different dev questions, seed 1 (`data2wiki-c`, namespace `w3`).
- Per sample, one run, arms `dense,dsge-dict,dense-2hop`, budget 1000, reference `dense`, reader `azure:gpt-5.4-mini-assistant-dev`, embedder `azure:text-embedding-3-small`. `dense` and `dsge-dict` replay from the existing cache at no cost, so only `dense-2hop` spends money.
- `dsge-dict` stands in for `dsge` because the two returned the same passages and answers on every question in both earlier runs (`bench/report-w2-eval-1-replay.md`, `bench/report-w3-eval-2.md`). The HydraDB arm is not rerun.
- A 5-question dry run in a separate run id checks wiring and cost. It is not used for any decision.

## Hypotheses and decision rule

- H5 (primary): DSGE minus `dense-2hop`, paired per question, 95% bootstrap interval, on each sample. For F1 and for all-gold, "DSGE better" means the lower bound is above 0, "no measured difference" means the interval contains 0, "dense-2hop better" means the upper bound is below 0.
- H6: `dense-2hop` minus `dense`, same rule. This says whether the model step helps vector search at all.
- H7 (reported, no direction): cost per question and retrieval and end-to-end latency of `dense-2hop` against DSGE and dense. DSGE makes no model call at query time.

Both samples are reported. If `dense-2hop` ties or beats DSGE on both, the README says the graph gain over a vector index with an LLM step is not shown and keeps the cost and latency comparison as the remaining difference.

## Limits stated now

- One prompt, one step, one fusion rule. A tuned iterative-retrieval method (IRCoT with several rounds) or a trained reranker could do better; this run does not test them.
- Both samples have already been scored for `dense` and `dsge`; only the new arm is unseen, and it is not tuned on them.
- Reader refusals (content filter) drop a question from every arm, as before.

## Budget

Estimate at the repository's deliberately high metered prices: about $0.6 per sample ($0.3 for the extra calls, $0.3 for the reader answers of the new arm). Hard cap `--cap-usd 0.9` per run.
