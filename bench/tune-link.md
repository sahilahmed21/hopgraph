# Link tuning on w2 (retrieval only, all-gold at 1,000 tokens)

n = 500. Plain DSGE (k = 0): 0.624.

| unit | k | all-gold |
|---|---|---|
| entity | 3 | 0.610 |
| entity | 5 | 0.602 |
| entity | 10 | 0.590 |
| entity | 20 | 0.568 |
| fact | 3 | 0.632 |
| fact | 5 | 0.622 |
| fact | 10 | 0.616 |
| fact | 20 | 0.576 |

Selected: unit `fact`, k 3, all-gold 0.632. Stop rule 1 (passed).
