# Tune grid (split=tune, n=50, budget=1000 tokens, graph read from HydraDB `full`)

| setting | evidence recall | all-gold | retrieval p50 ms |
|---|---|---|---|
| dense | 0.702 | 0.380 | 11 |
| S=3 lam=0.3 hub=10 | 0.728 | 0.440 | 78 |
| S=3 lam=0.3 hub=30 | 0.727 | 0.440 | 90 |
| S=3 lam=0.6 hub=10 | 0.723 | 0.440 | 76 |
| S=3 lam=0.6 hub=30 | 0.715 | 0.420 | 83 |
| S=3 lam=1.0 hub=10 | 0.692 | 0.420 | 79 |
| S=3 lam=1.0 hub=30 | 0.677 | 0.400 | 77 |
| S=5 lam=0.3 hub=10 | 0.755 | 0.480 | 135 |
| S=5 lam=0.3 hub=30 | 0.750 | 0.480 | 141 |
| S=5 lam=0.6 hub=10 | 0.757 | 0.500 | 138 |
| S=5 lam=0.6 hub=30 | 0.735 | 0.460 | 142 |
| S=5 lam=1.0 hub=10 | 0.723 | 0.440 | 140 |
| S=5 lam=1.0 hub=30 | 0.712 | 0.440 | 137 |

Chosen (frozen in `frozen.json`): seeds=5, lambda=0.6, hub cap=10.
