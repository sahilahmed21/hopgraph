# C5. Eval harness

## Responsibility
Run every arm on every question with the same reader, score, compute statistics, and make every published number reproducible with `make eval`.

## Owned state
`results.sqlite` (the only database) and `runs/<run_id>/manifest.json`.

```
runs(run_id PK, created_at, git_sha, data_hash, snapshot_hash, config_json, status)
answers(run_id, qid, arm, PK(run_id,qid,arm), pids_json, tokens, retr_ms, e2e_ms,
        answer, em, f1, recall, all_gold, cost_usd, error)
llm_calls(call_id PK, run_id, cache_key, provider, model, in_tok, out_tok, usd, ms, cached)
```

Writes are `INSERT OR REPLACE` on `(run_id, qid, arm)`, so a crashed run resumes by skipping finished rows. One writer process, so no locks.

## Interface
```
make data            # C2
make ingest          # C2
make eval            # replay from cache, offline, free
make eval FRESH=1    # call providers
make report          # tables
```

## Decisions
1. **Paired design.** Same questions, same reader, same prompt for every arm. Paired bootstrap 95% CI on the F1 difference against the best baseline; McNemar on EM. Rejected: unpaired means (too noisy at about 200 questions).
2. **Metrics.** SQuAD-normalised EM and F1, best over answer and aliases. Also evidence recall, all-gold rate, tokens, p50/p95 latency, dollars per question. All split by hop count.
3. **Fixed tuning and eval splits.** Seeded, disjoint. Eval split runs once at the end; its hash goes in the manifest.
4. **Manifest per run** records git sha, data hash, snapshot hash, models, budget, seed.

## Failure handling
| Failure | Response |
|---|---|
| Error row in any arm | Question excluded from paired stats for all arms; count shown |
| Spend cap hit | Run marked `partial`; resume with the same `run_id` |
| Different data hash on resume | Refuse to resume |

## Acceptance test
Two `make eval` runs from the cache give byte-identical tables.

## TBD
- Reader model.
- LLM judge (optional).
- Eval set size and minimum detectable effect.
- Whether the demo reads from `results.sqlite` or runs live.
