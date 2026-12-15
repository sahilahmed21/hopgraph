# Run b4-w3

Paired questions: 499 (excluded for errors or gaps: 1). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.455 | 0.527 | 0.742 | 0.471 | 998 | 35.6 | 1708 | 2542 | 0.00055 |
| dsge-dict | 0.509 | 0.598 | 0.814 | 0.607 | 998 | 51.1 | 1760 | 2740 | 0.00055 |
| dense-2hop | 0.479 | 0.568 | 0.782 | 0.565 | 994 | 69.5 | 1758 | 2264 | 0.00100 |
| dsge-fact | 0.507 | 0.595 | 0.823 | 0.615 | 998 | 74.2 | 1828 | 2755 | 0.00055 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge-dict | +0.071 [+0.039, +0.106] | 54 / 27 (p=0.004) | +0.136 [+0.104, +0.170] |
| dense-2hop | +0.042 [+0.001, +0.082] | 62 / 50 (p=0.299) | +0.094 [+0.046, +0.144] |
| dsge-fact | +0.068 [+0.036, +0.102] | 52 / 26 (p=0.004) | +0.144 [+0.110, +0.180] |

## By hop count

| hops | n | dense F1 / all-gold | dsge-dict F1 / all-gold | dense-2hop F1 / all-gold | dsge-fact F1 / all-gold |
|---|---|---|---|---|---|
| 2 | 401 | 0.490 / 0.584 | 0.572 / 0.738 | 0.550 / 0.673 | 0.577 / 0.748 |
| 4 | 98 | 0.679 / 0.010 | 0.704 / 0.071 | 0.643 / 0.122 | 0.668 / 0.071 |

## Paired vs `dense-2hop` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dense | -0.042 [-0.082, -0.001] | 50 / 62 (p=0.299) | -0.094 [-0.144, -0.046] |
| dsge-dict | +0.030 [-0.007, +0.068] | 53 / 38 (p=0.142) | +0.042 [-0.004, +0.086] |
| dsge-fact | +0.027 [-0.010, +0.065] | 53 / 39 (p=0.175) | +0.050 [+0.004, +0.096] |

## Paired vs `dsge-dict` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dense | -0.071 [-0.106, -0.039] | 27 / 54 (p=0.004) | -0.136 [-0.170, -0.104] |
| dense-2hop | -0.030 [-0.068, +0.007] | 38 / 53 (p=0.142) | -0.042 [-0.086, +0.004] |
| dsge-fact | -0.003 [-0.018, +0.011] | 7 / 8 (p=1.000) | +0.008 [+0.002, +0.016] |

Pre-registration: `bench/prereg-link.md` (Part A). The link setting (`fact`, k 3) was selected on w2 only (`bench/tune-link.md`); this is the single confirmation run. Reader `azure:gpt-5.4-mini-assistant-dev`. Latency columns come from replayed reader answers and are not a latency claim.
