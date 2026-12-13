# Mechanism: run `eval-final-2` (150 paired questions)

- Gold paragraphs DSGE packed that dense did not: **22** in 21 questions. Lost: 19 in 18.
- All-gold (every needed paragraph in context) flipped up in **14** questions and down in 8.
- Exact-match wins for DSGE: 7, of which 3 had an added gold paragraph. Losses: 3, of which 2 had a lost gold paragraph.

Dense rank of the 22 added gold paragraphs (1 = most similar to the question; a 1,000-token budget holds about 10 paragraphs): median 11.5, 25th percentile 8, 75th percentile 15, max 41.

| within dense top-k | 10 | 20 | 50 | 100 |
|---|---|---|---|---|
| added gold paragraphs | 10 | 18 | 22 | 22 |

| question group | n | all-gold dense | all-gold DSGE | EM dense | EM DSGE | F1 dense | F1 DSGE |
|---|---|---|---|---|---|---|---|
| 2 hops | 86 | 0.558 | 0.640 | 0.349 | 0.372 | 0.482 | 0.506 |
| 3 hops | 39 | 0.205 | 0.154 | 0.256 | 0.205 | 0.417 | 0.327 |
| 4 hops | 25 | 0.000 | 0.040 | 0.120 | 0.280 | 0.257 | 0.403 |
