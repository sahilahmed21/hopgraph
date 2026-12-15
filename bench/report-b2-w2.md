# Run b2-w2

Paired questions: 496 (excluded for errors or gaps: 4). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.460 | 0.528 | 0.750 | 0.484 | 998 | 13.7 | 1706 | 2764 | 0.00055 |
| dsge-dict | 0.520 | 0.591 | 0.827 | 0.625 | 998 | 17.5 | 1763 | 2962 | 0.00055 |
| dense-2hop | 0.522 | 0.600 | 0.809 | 0.617 | 995 | 2983.3 | 4630 | 5254 | 0.00100 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge-dict | +0.063 [+0.032, +0.095] | 49 / 19 (p=0.000) | +0.141 [+0.109, +0.173] |
| dense-2hop | +0.072 [+0.033, +0.111] | 67 / 36 (p=0.003) | +0.133 [+0.089, +0.179] |

## By hop count

| hops | n | dense F1 / all-gold | dsge-dict F1 / all-gold | dense-2hop F1 / all-gold |
|---|---|---|---|---|
| 2 | 400 | 0.492 / 0.600 | 0.565 / 0.762 | 0.574 / 0.745 |
| 4 | 96 | 0.679 / 0.000 | 0.700 / 0.052 | 0.710 / 0.083 |

## Paired vs `dense-2hop` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dense | -0.072 [-0.111, -0.033] | 36 / 67 (p=0.003) | -0.133 [-0.179, -0.089] |
| dsge-dict | -0.009 [-0.048, +0.030] | 51 / 52 (p=1.000) | +0.008 [-0.030, +0.046] |

Pre-registration: `bench/prereg-baseline2.md`. Latency is from a live run at concurrency 4 against Azure; the model call of `dense-2hop` sits inside its retrieval time. `dsge-dict` stands in for `dsge` (identical passages and answers on every question in the earlier HydraDB runs).
