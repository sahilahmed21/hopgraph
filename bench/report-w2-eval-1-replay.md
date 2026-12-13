# Run w2-eval-1-replay

Paired questions: 496 (excluded for errors or gaps: 4). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| closed | 0.242 | 0.328 | 0.000 | 0.000 | 0 | 0.0 | 1528 | 2507 | 0.00000 |
| bm25 | 0.433 | 0.485 | 0.678 | 0.377 | 998 | 22.7 | 1723 | 2771 | 0.00000 |
| dense | 0.460 | 0.528 | 0.750 | 0.484 | 998 | 13.5 | 1702 | 2771 | 0.00000 |
| hybrid | 0.448 | 0.506 | 0.742 | 0.466 | 995 | 19.0 | 1699 | 2640 | 0.00000 |
| dsge | 0.520 | 0.591 | 0.827 | 0.625 | 998 | 834.5 | 2688 | 3847 | 0.00000 |
| dsge-dict | 0.520 | 0.591 | 0.827 | 0.625 | 998 | 20.1 | 1765 | 2959 | 0.00000 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| closed | -0.200 [-0.245, -0.156] | 22 / 130 (p=0.000) | -0.484 [-0.530, -0.442] |
| bm25 | -0.044 [-0.078, -0.009] | 33 / 46 (p=0.177) | -0.107 [-0.139, -0.077] |
| hybrid | -0.022 [-0.053, +0.009] | 27 / 33 (p=0.519) | -0.018 [-0.042, +0.006] |
| dsge | +0.063 [+0.032, +0.095] | 49 / 19 (p=0.000) | +0.141 [+0.109, +0.173] |
| dsge-dict | +0.063 [+0.032, +0.095] | 49 / 19 (p=0.000) | +0.141 [+0.109, +0.173] |

## By hop count

| hops | n | closed F1 / all-gold | bm25 F1 / all-gold | dense F1 / all-gold | hybrid F1 / all-gold | dsge F1 / all-gold | dsge-dict F1 / all-gold |
|---|---|---|---|---|---|---|---|
| 2 | 400 | 0.304 / 0.000 | 0.413 / 0.465 | 0.492 / 0.600 | 0.472 / 0.573 | 0.565 / 0.762 | 0.565 / 0.762 |
| 4 | 96 | 0.429 / 0.000 | 0.783 / 0.010 | 0.679 / 0.000 | 0.651 / 0.021 | 0.700 / 0.052 | 0.700 / 0.052 |
