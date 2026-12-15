# Run b3-4omini

Paired questions: 499 (excluded for errors or gaps: 1). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.395 | 0.473 | 0.742 | 0.471 | 998 | 35.4 | 1581 | 2311 | 0.00016 |
| dsge-dict | 0.441 | 0.539 | 0.814 | 0.607 | 998 | 47.8 | 1610 | 2395 | 0.00016 |
| dense-2hop | 0.325 | 0.456 | 0.698 | 0.435 | 995 | 3009.0 | 4585 | 6116 | 0.00029 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge-dict | +0.066 [+0.037, +0.095] | 39 / 16 (p=0.003) | +0.136 [+0.104, +0.170] |
| dense-2hop | -0.017 [-0.060, +0.027] | 47 / 82 (p=0.003) | -0.036 [-0.088, +0.016] |

## By hop count

| hops | n | dense F1 / all-gold | dsge-dict F1 / all-gold | dense-2hop F1 / all-gold |
|---|---|---|---|---|
| 2 | 401 | 0.424 / 0.584 | 0.510 / 0.738 | 0.459 / 0.534 |
| 4 | 98 | 0.673 / 0.010 | 0.656 / 0.071 | 0.447 / 0.031 |

## Paired vs `dense-2hop` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dense | +0.017 [-0.027, +0.060] | 82 / 47 (p=0.003) | +0.036 [-0.016, +0.088] |
| dsge-dict | +0.082 [+0.040, +0.125] | 96 / 38 (p=0.000) | +0.172 [+0.126, +0.220] |

Pre-registration: `bench/prereg-link.md` (Part B). Retrieval is identical across readers for `dense` and `dsge-dict`; `dense-2hop` uses the same reader for its follow-up query. Prices are assumptions and comparable only inside one reader. Latency is from a live run at concurrency 4.
