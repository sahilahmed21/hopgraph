# Run tune-reader-1

Paired questions: 50 (excluded for errors or gaps: 0). Latency from a replay run reflects stored provider latency for the reader but not for query embeddings; use a fresh run for latency claims.

| arm | EM | F1 | recall | all-gold | tokens | retr p50 ms | e2e p50 ms | e2e p95 ms | $/question |
|---|---|---|---|---|---|---|---|---|---|
| closed | 0.060 | 0.182 | 0.000 | 0.000 | 0 | 0.0 | 1512 | 2117 | 0.00004 |
| bm25 | 0.120 | 0.269 | 0.438 | 0.100 | 990 | 22.4 | 1708 | 2049 | 0.00050 |
| dense | 0.340 | 0.516 | 0.702 | 0.380 | 989 | 10.9 | 1636 | 2080 | 0.00051 |
| hybrid | 0.200 | 0.374 | 0.567 | 0.200 | 989 | 21.3 | 1695 | 2165 | 0.00051 |
| dsge | 0.420 | 0.581 | 0.757 | 0.500 | 987 | 158.4 | 1910 | 2343 | 0.00051 |
| dsge-dict | 0.420 | 0.581 | 0.757 | 0.500 | 987 | 13.2 | 1698 | 2122 | 0.00051 |

## Paired vs `dense` (positive = arm better)

| arm | F1 diff [95% CI] | EM only-arm / only-ref (McNemar p) | all-gold diff [95% CI] |
|---|---|---|---|
| closed | -0.334 [-0.464, -0.198] | 1 / 15 (p=0.001) | -0.380 [-0.520, -0.260] |
| bm25 | -0.247 [-0.393, -0.100] | 3 / 14 (p=0.013) | -0.280 [-0.420, -0.140] |
| hybrid | -0.142 [-0.261, -0.022] | 3 / 10 (p=0.092) | -0.180 [-0.300, -0.060] |
| dsge | +0.065 [-0.045, +0.175] | 7 / 3 (p=0.344) | +0.120 [+0.000, +0.240] |
| dsge-dict | +0.065 [-0.045, +0.175] | 7 / 3 (p=0.344) | +0.120 [+0.000, +0.240] |

## By hop count

| hops | n | closed F1 / all-gold | bm25 F1 / all-gold | dense F1 / all-gold | hybrid F1 / all-gold | dsge F1 / all-gold | dsge-dict F1 / all-gold |
|---|---|---|---|---|---|---|---|
| 2 | 23 | 0.182 / 0.000 | 0.230 / 0.217 | 0.553 / 0.609 | 0.364 / 0.391 | 0.567 / 0.739 | 0.567 / 0.739 |
| 3 | 17 | 0.210 / 0.000 | 0.347 / 0.000 | 0.393 / 0.235 | 0.476 / 0.000 | 0.684 / 0.412 | 0.684 / 0.412 |
| 4 | 10 | 0.137 / 0.000 | 0.226 / 0.000 | 0.640 / 0.100 | 0.223 / 0.100 | 0.440 / 0.100 | 0.440 / 0.100 |
