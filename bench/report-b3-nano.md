# Run b3-nano

Paired questions: 499 (excluded for errors or gaps: 1). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.323 | 0.396 | 0.742 | 0.471 | 998 | 18.3 | 1873 | 2580 | 0.00011 |
| dsge-dict | 0.397 | 0.480 | 0.814 | 0.607 | 998 | 23.5 | 1893 | 2485 | 0.00011 |
| dense-2hop | 0.341 | 0.443 | 0.769 | 0.549 | 994 | 3294.5 | 5175 | 6665 | 0.00020 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge-dict | +0.084 [+0.054, +0.116] | 50 / 13 (p=0.000) | +0.136 [+0.104, +0.170] |
| dense-2hop | +0.047 [+0.012, +0.082] | 43 / 34 (p=0.362) | +0.078 [+0.036, +0.120] |

## By hop count

| hops | n | dense F1 / all-gold | dsge-dict F1 / all-gold | dense-2hop F1 / all-gold |
|---|---|---|---|---|
| 2 | 401 | 0.358 / 0.584 | 0.461 / 0.738 | 0.426 / 0.658 |
| 4 | 98 | 0.551 / 0.010 | 0.559 / 0.071 | 0.512 / 0.102 |

## Paired vs `dense-2hop` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dense | -0.047 [-0.082, -0.012] | 34 / 43 (p=0.362) | -0.078 [-0.120, -0.036] |
| dsge-dict | +0.038 [+0.000, +0.075] | 59 / 31 (p=0.004) | +0.058 [+0.016, +0.100] |

Pre-registration: `bench/prereg-link.md` (Part B). Retrieval is identical across readers for `dense` and `dsge-dict`; `dense-2hop` uses the same reader for its follow-up query. Prices are assumptions and comparable only inside one reader. Latency is from a live run at concurrency 4.
