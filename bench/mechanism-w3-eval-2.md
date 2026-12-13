# Mechanism: run `w3-eval-2` (499 paired questions)

- Gold paragraphs DSGE packed that dense did not: **102** in 98 questions. Lost: 19 in 18.
- All-gold (every needed paragraph in context) flipped up in **74** questions and down in 6.
- Exact-match wins for DSGE: 54, of which 34 had an added gold paragraph. Losses: 27, of which 4 had a lost gold paragraph.

Dense rank of the 102 added gold paragraphs (1 = most similar to the question; a 1,000-token budget holds about 10 paragraphs): median 32.5, 25th percentile 15, 75th percentile 65, max 368.

| within dense top-k | 10 | 20 | 50 | 100 |
|---|---|---|---|---|
| added gold paragraphs | 16 | 34 | 65 | 86 |

| question group | n | all-gold dense | all-gold DSGE | EM dense | EM DSGE | F1 dense | F1 DSGE |
|---|---|---|---|---|---|---|---|
| bridge_comparison | 98 | 0.010 | 0.071 | 0.673 | 0.704 | 0.679 | 0.704 |
| comparison | 124 | 0.976 | 0.935 | 0.871 | 0.855 | 0.871 | 0.855 |
| compositional | 207 | 0.357 | 0.628 | 0.169 | 0.309 | 0.256 | 0.434 |
| inference | 70 | 0.557 | 0.714 | 0.257 | 0.214 | 0.506 | 0.480 |
