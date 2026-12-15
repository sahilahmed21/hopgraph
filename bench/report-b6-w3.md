# Run b6-w3

Paired questions: 499 (excluded for errors or gaps: 1). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.455 | 0.527 | 0.742 | 0.471 | 998 | 13.4 | 1694 | 2539 | 0.00055 |
| dense-2hop | 0.479 | 0.568 | 0.782 | 0.565 | 994 | 25.7 | 1720 | 2163 | 0.00100 |
| dsge-dict | 0.509 | 0.598 | 0.814 | 0.607 | 998 | 18.0 | 1717 | 2667 | 0.00055 |
| dsge-2hop | 0.505 | 0.600 | 0.843 | 0.655 | 994 | 37.2 | 1779 | 2156 | 0.00099 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dense-2hop | +0.042 [+0.001, +0.082] | 62 / 50 (p=0.299) | +0.094 [+0.046, +0.144] |
| dsge-dict | +0.071 [+0.039, +0.106] | 54 / 27 (p=0.004) | +0.136 [+0.104, +0.170] |
| dsge-2hop | +0.073 [+0.030, +0.116] | 76 / 51 (p=0.033) | +0.184 [+0.132, +0.238] |

## By hop count

| hops | n | dense F1 / all-gold | dense-2hop F1 / all-gold | dsge-dict F1 / all-gold | dsge-2hop F1 / all-gold |
|---|---|---|---|---|---|
| 2 | 401 | 0.490 / 0.584 | 0.550 / 0.673 | 0.572 / 0.738 | 0.600 / 0.778 |
| 4 | 98 | 0.679 / 0.010 | 0.643 / 0.122 | 0.704 / 0.071 | 0.599 / 0.153 |
