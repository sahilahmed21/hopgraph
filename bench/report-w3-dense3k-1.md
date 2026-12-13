# Run w3-dense3k-1

Paired questions: 497 (excluded for errors or gaps: 3). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.483 | 0.564 | 0.804 | 0.581 | 2998 | 11.4 | 1706 | 2598 | 0.00154 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|

## By hop count

| hops | n | dense F1 / all-gold |
|---|---|---|
| 2 | 399 | 0.532 / 0.717 |
| 4 | 98 | 0.694 / 0.031 |
