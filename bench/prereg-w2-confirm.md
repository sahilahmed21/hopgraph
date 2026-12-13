# Pre-registration: 2WikiMultiHopQA confirmation run

This file is committed and pushed before the sample below is drawn or any of its questions is seen. The run happens once, and its result is reported whatever it shows. Nothing in the method changes between `w2-eval-1` and this run.

## Why

`w2-eval-1` (500 dev questions, seed 0) is the only 2Wiki result. Its finding (DSGE beats dense at equal tokens) came from one sample. This run tests whether it replicates on questions the system has never seen. It also adds a baseline that gives dense retrieval three times the context.

## Sample

- Source: 2WikiMultihopQA dev (`data2wiki/raw/dev.jsonl`, same file as `w2-eval-1`).
- Command: `proveit data2wiki --out data2wiki-c --n 500 --seed 1 --exclude data2wiki/questions.jsonl`.
- The 500 question ids of `w2-eval-1` are excluded, so no question overlaps.
- Same usability filter as before: duplicate context titles are dropped; gold paragraphs are identified by title.
- All questions are split `eval`; there is no tuning on them.

## Frozen method (unchanged)

- DSGE setting: `bench/frozen.json` (seeds 5, lam 0.6, hub_cap 10, budget 1000), chosen on MuSiQue tune.
- Extractor and reader: `azure:gpt-5.4-mini-assistant-dev`. Embedder: `azure:text-embedding-3-small`.
- Graph: SelfGraph extraction into SQLite (`results/w3.sqlite`), then replayed from cache into HydraDB namespace `w3`.
- Same packer, prompt, metrics and paired statistics as `w2-eval-1`.

## Runs

1. `w3-eval-1`: arms `dense,dsge,dsge-dict`, budget 1000, reference `dense`.
2. `w3-dense3k-1`: arm `dense`, budget 3000.

## Hypotheses and decision rule

- H1 (primary): DSGE F1 minus dense F1 at 1,000 tokens is greater than 0. Confirmed if the paired 95% bootstrap CI lower bound is above 0.
- H2: DSGE all-gold minus dense all-gold is greater than 0, judged by the same CI rule.
- H3: The plain-dict control `dsge-dict` matches `dsge` within ±0.02 F1. This is expected and reported as such.
- H4 (secondary): DSGE at 1,000 tokens vs dense at 3,000 tokens, paired on the same questions, F1 and all-gold with 95% CIs. No direction is predicted; the result is reported either way.

Questions with reader errors (for example content-filter refusals) are dropped from pairing, as in `w2-eval-1`, and counted in the report.

## Budget

Estimate: about $4.5 for extraction, $0.7 for `w3-eval-1` and $0.8 for `w3-dense3k-1`, about $6 in total. Hard caps: `--cap-usd 5.5` for ingest and `--cap-usd 1` for each eval run.

## Reporting

`bench/report-w3-eval-1.md` and `bench/report-w3-dense3k-1.md`, plus an H4 paired table, go into the README next to `w2-eval-1`, whatever they show. If H1 fails, the README states that the 2Wiki gain did not replicate.

## Amendment 1 (2026-12-13, before any w3 eval call; extraction in progress)

The harness had a bug: identical concurrent reader calls from two arms could get different replies, but the cache kept only one, so a replay of `w2-eval-1` differed on 18 of 2,480 answers. Commit 4836ecb makes identical concurrent calls share one provider call. The method (retrieval, packer, prompt, reader, metrics) is unchanged. `w3-eval-1` and `w3-dense3k-1` run with this fix, so their numbers replay exactly from cache. `w2-eval-1` and the MuSiQue run are rescored in replay mode, and those replayed numbers are the ones reported.
