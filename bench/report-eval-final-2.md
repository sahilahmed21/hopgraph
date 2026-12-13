# Run eval-final-2

Paired questions: 150 (excluded for errors or gaps: 0). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| closed | 0.067 | 0.178 | 0.000 | 0.000 | 0 | 0.0 | 1534 | 2802 | 0.00004 |
| bm25 | 0.127 | 0.232 | 0.500 | 0.167 | 988 | 31.7 | 1744 | 3191 | 0.00050 |
| dense | 0.287 | 0.428 | 0.670 | 0.373 | 989 | 13.6 | 1697 | 3055 | 0.00051 |
| hybrid | 0.267 | 0.373 | 0.606 | 0.253 | 988 | 25.8 | 1707 | 2511 | 0.00051 |
| dsge | 0.313 | 0.442 | 0.683 | 0.413 | 990 | 905.4 | 2773 | 4753 | 0.00051 |
| dsge-dict | 0.313 | 0.442 | 0.683 | 0.413 | 990 | 18.5 | 1820 | 3614 | 0.00051 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| closed | -0.250 [-0.324, -0.177] | 3 / 36 (p=0.000) | -0.373 [-0.453, -0.293] |
| bm25 | -0.196 [-0.262, -0.129] | 5 / 29 (p=0.000) | -0.207 [-0.293, -0.120] |
| hybrid | -0.055 [-0.115, +0.002] | 10 / 13 (p=0.678) | -0.120 [-0.187, -0.053] |
| dsge | +0.014 [-0.028, +0.058] | 7 / 3 (p=0.344) | +0.040 [-0.020, +0.100] |
| dsge-dict | +0.014 [-0.028, +0.058] | 7 / 3 (p=0.344) | +0.040 [-0.020, +0.100] |

## By hop count

| hops | n | closed F1 / all-gold | bm25 F1 / all-gold | dense F1 / all-gold | hybrid F1 / all-gold | dsge F1 / all-gold | dsge-dict F1 / all-gold |
|---|---|---|---|---|---|---|---|
| 2 | 86 | 0.197 / 0.000 | 0.266 / 0.267 | 0.482 / 0.558 | 0.384 / 0.407 | 0.506 / 0.640 | 0.506 / 0.640 |
| 3 | 39 | 0.168 / 0.000 | 0.171 / 0.051 | 0.417 / 0.205 | 0.326 / 0.077 | 0.327 / 0.154 | 0.327 / 0.154 |
| 4 | 25 | 0.127 / 0.000 | 0.208 / 0.000 | 0.257 / 0.000 | 0.404 / 0.000 | 0.403 / 0.040 | 0.403 / 0.040 |
