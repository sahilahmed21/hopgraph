# Run b5-w3-hydra

Paired questions: 499 (excluded for errors or gaps: 1). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.455 | 0.527 | 0.742 | 0.471 | 998 | 23.0 | 1710 | 2552 | 0.00055 |
| dsge-fact | 0.507 | 0.595 | 0.823 | 0.615 | 998 | 46.4 | 1804 | 2730 | 0.00055 |
| dsge-fact-hydra | 0.507 | 0.595 | 0.823 | 0.615 | 998 | 474.9 | 2325 | 3339 | 0.00055 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge-fact | +0.068 [+0.036, +0.102] | 52 / 26 (p=0.004) | +0.144 [+0.110, +0.180] |
| dsge-fact-hydra | +0.068 [+0.036, +0.102] | 52 / 26 (p=0.004) | +0.144 [+0.110, +0.180] |

## By hop count

| hops | n | dense F1 / all-gold | dsge-fact F1 / all-gold | dsge-fact-hydra F1 / all-gold |
|---|---|---|---|---|
| 2 | 401 | 0.490 / 0.584 | 0.577 / 0.748 | 0.577 / 0.748 |
| 4 | 98 | 0.679 / 0.010 | 0.668 / 0.071 | 0.668 / 0.071 |

Same link arm on the dict index and on HydraDB (namespace w3), run at concurrency 1. Reader answers replay from the cache, so the accuracy columns repeat the b4-w3 run; retrieval latency is live.
