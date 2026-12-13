# Mechanism: run `w2-eval-1-replay` (496 paired questions)

- Gold paragraphs DSGE packed that dense did not: **107** in 105 questions. Lost: 18 in 18.
- All-gold (every needed paragraph in context) flipped up in **73** questions and down in 3.
- Exact-match wins for DSGE: 49, of which 33 had an added gold paragraph. Losses: 19, of which 4 had a lost gold paragraph.

Dense rank of the 107 added gold paragraphs (1 = most similar to the question; a 1,000-token budget holds about 10 paragraphs): median 33, 25th percentile 12, 75th percentile 70, max 434.

| within dense top-k | 10 | 20 | 50 | 100 |
|---|---|---|---|---|
| added gold paragraphs | 22 | 40 | 68 | 88 |

| question group | n | all-gold dense | all-gold DSGE | EM dense | EM DSGE | F1 dense | F1 DSGE |
|---|---|---|---|---|---|---|---|
| bridge_comparison | 96 | 0.000 | 0.052 | 0.677 | 0.698 | 0.679 | 0.700 |
| comparison | 113 | 0.956 | 0.938 | 0.841 | 0.814 | 0.841 | 0.814 |
| compositional | 224 | 0.433 | 0.679 | 0.228 | 0.353 | 0.318 | 0.461 |
| inference | 63 | 0.556 | 0.746 | 0.270 | 0.317 | 0.486 | 0.490 |
