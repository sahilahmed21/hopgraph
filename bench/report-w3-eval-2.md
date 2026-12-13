# Run w3-eval-2

Paired questions: 499 (excluded for errors or gaps: 1). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.455 | 0.527 | 0.742 | 0.471 | 998 | 10.2 | 1689 | 2534 | 0.00055 |
| dsge | 0.509 | 0.598 | 0.814 | 0.607 | 998 | 618.4 | 2339 | 3234 | 0.00055 |
| dsge-dict | 0.509 | 0.598 | 0.814 | 0.607 | 998 | 16.3 | 1714 | 2666 | 0.00055 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge | +0.071 [+0.039, +0.106] | 54 / 27 (p=0.004) | +0.136 [+0.104, +0.170] |
| dsge-dict | +0.071 [+0.039, +0.106] | 54 / 27 (p=0.004) | +0.136 [+0.104, +0.170] |

## By hop count

| hops | n | dense F1 / all-gold | dsge F1 / all-gold | dsge-dict F1 / all-gold |
|---|---|---|---|---|
| 2 | 401 | 0.490 / 0.584 | 0.572 / 0.738 | 0.572 / 0.738 |
| 4 | 98 | 0.679 / 0.010 | 0.704 / 0.071 | 0.704 / 0.071 |
