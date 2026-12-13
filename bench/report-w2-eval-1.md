# Run w2-eval-1

Paired questions: 496 (excluded for errors or gaps: 4). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| closed | 0.242 | 0.328 | 0.000 | 0.000 | 0 | 0.0 | 1528 | 2507 | 0.00004 |
| bm25 | 0.433 | 0.486 | 0.678 | 0.377 | 998 | 17.2 | 1716 | 2765 | 0.00054 |
| dense | 0.462 | 0.528 | 0.750 | 0.484 | 998 | 10.1 | 1701 | 2738 | 0.00055 |
| hybrid | 0.448 | 0.506 | 0.742 | 0.466 | 995 | 14.2 | 1693 | 2636 | 0.00055 |
| dsge | 0.528 | 0.600 | 0.827 | 0.625 | 998 | 190.4 | 1885 | 2866 | 0.00055 |
| dsge-dict | 0.524 | 0.596 | 0.827 | 0.625 | 998 | 12.5 | 1706 | 2654 | 0.00055 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| closed | -0.200 [-0.245, -0.156] | 22 / 131 (p=0.000) | -0.484 [-0.530, -0.442] |
| bm25 | -0.043 [-0.077, -0.008] | 33 / 47 (p=0.146) | -0.107 [-0.139, -0.077] |
| hybrid | -0.022 [-0.053, +0.009] | 26 / 33 (p=0.435) | -0.018 [-0.042, +0.006] |
| dsge | +0.072 [+0.039, +0.105] | 54 / 21 (p=0.000) | +0.141 [+0.109, +0.173] |
| dsge-dict | +0.068 [+0.036, +0.100] | 51 / 20 (p=0.000) | +0.141 [+0.109, +0.173] |

## By hop count

| hops | n | closed F1 / all-gold | bm25 F1 / all-gold | dense F1 / all-gold | hybrid F1 / all-gold | dsge F1 / all-gold | dsge-dict F1 / all-gold |
|---|---|---|---|---|---|---|---|
| 2 | 400 | 0.304 / 0.000 | 0.414 / 0.465 | 0.492 / 0.600 | 0.472 / 0.573 | 0.571 / 0.762 | 0.566 / 0.762 |
| 4 | 96 | 0.429 / 0.000 | 0.783 / 0.010 | 0.679 / 0.000 | 0.651 / 0.021 | 0.721 / 0.052 | 0.721 / 0.052 |
