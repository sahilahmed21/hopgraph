# `w3-eval-2`/dsge vs `w3-dense3k-1`/dense

Paired questions: 497 (dropped for an error in either row: 2).

| arm | mean context tokens | EM | F1 | all-gold |
|---|---|---|---|---|
| w3-eval-2 / dsge | 998 | 0.511 | 0.601 | 0.610 |
| w3-dense3k-1 / dense | 2998 | 0.483 | 0.564 | 0.581 |

Difference (first minus second): F1 +0.036 [+0.005, +0.068]; all-gold +0.028 [-0.006, +0.062]; EM only-first 40 / only-second 26 (McNemar p=0.109).

