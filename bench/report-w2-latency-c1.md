# Run w2-latency-c1

Paired questions: 496 (excluded for errors or gaps: 4). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| dense | 0.460 | 0.528 | 0.750 | 0.484 | 998 | 9.8 | 1698 | 2751 | 0.00000 |
| dsge | 0.520 | 0.591 | 0.827 | 0.625 | 998 | 162.3 | 1929 | 3119 | 0.00000 |
| dsge-dict | 0.520 | 0.591 | 0.827 | 0.625 | 998 | 12.4 | 1752 | 2952 | 0.00000 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| dsge | +0.063 [+0.032, +0.095] | 49 / 19 (p=0.000) | +0.141 [+0.109, +0.173] |
| dsge-dict | +0.063 [+0.032, +0.095] | 49 / 19 (p=0.000) | +0.141 [+0.109, +0.173] |

## By hop count

| hops | n | dense F1 / all-gold | dsge F1 / all-gold | dsge-dict F1 / all-gold |
|---|---|---|---|---|
| 2 | 400 | 0.492 / 0.600 | 0.565 / 0.762 | 0.565 / 0.762 |
| 4 | 96 | 0.679 / 0.000 | 0.700 / 0.052 | 0.700 / 0.052 |
