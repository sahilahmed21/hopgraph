# Router (exploratory; bench/prereg-router.md)

w2 retrieval only, 497 questions, all-gold at 1,000 tokens

| arm | all-gold |
|---|---|
| dense-2hop | 0.618 |
| dsge-dict | 0.626 |
| dsge-2hop | 0.702 |
| dsge-route | 0.740 |

w3 replay, 499 paired questions

| arm | F1 | all-gold |
|---|---|---|
| dense-2hop | 0.568 | 0.565 |
| dsge-dict | 0.598 | 0.607 |
| dsge-2hop | 0.600 | 0.655 |
| dsge-route | 0.638 | 0.725 |

- dsge-route minus dense-2hop f1: +0.070 [+0.037, +0.103]
- dsge-route minus dense-2hop all_gold: +0.160 [+0.122, +0.198]
- dsge-route minus dsge-dict f1: +0.040 [+0.015, +0.066]
- dsge-route minus dsge-dict all_gold: +0.118 [+0.086, +0.150]
- dsge-route minus dsge-2hop f1: +0.039 [+0.013, +0.065]
- dsge-route minus dsge-2hop all_gold: +0.070 [+0.040, +0.100]
