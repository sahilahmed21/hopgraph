# Run b2-w3

Paired questions: 499 (excluded for errors or gaps: 1). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.455 | 0.527 | 0.742 | 0.471 | 998 | 15.0 | 1695 | 2538 | 0.00055 |
| dsge-dict | 0.509 | 0.598 | 0.814 | 0.607 | 998 | 19.1 | 1716 | 2686 | 0.00055 |
| dense-2hop | 0.479 | 0.568 | 0.782 | 0.565 | 994 | 3017.8 | 4722 | 5445 | 0.00100 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge-dict | +0.071 [+0.039, +0.106] | 54 / 27 (p=0.004) | +0.136 [+0.104, +0.170] |
| dense-2hop | +0.042 [+0.001, +0.082] | 62 / 50 (p=0.299) | +0.094 [+0.046, +0.144] |

## By hop count

| hops | n | dense F1 / all-gold | dsge-dict F1 / all-gold | dense-2hop F1 / all-gold |
|---|---|---|---|---|
| 2 | 401 | 0.490 / 0.584 | 0.572 / 0.738 | 0.550 / 0.673 |
| 4 | 98 | 0.679 / 0.010 | 0.704 / 0.071 | 0.643 / 0.122 |

## Paired vs `dense-2hop` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dense | -0.042 [-0.082, -0.001] | 50 / 62 (p=0.299) | -0.094 [-0.144, -0.046] |
| dsge-dict | +0.030 [-0.007, +0.068] | 53 / 38 (p=0.142) | +0.042 [-0.004, +0.086] |

Pre-registration: `bench/prereg-baseline2.md`. Latency is from a live run at concurrency 4 against Azure; the model call of `dense-2hop` sits inside its retrieval time. `dsge-dict` stands in for `dsge` (identical passages and answers on every question in the earlier HydraDB runs).
