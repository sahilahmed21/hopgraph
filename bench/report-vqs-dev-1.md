# VersionQA-Software report: vqs-dev-1

Questions answered by every arm: 163. Rows with errors dropped from pairing: naive 0, vfilter 0, vfilter-diff 0, graph 0, graph-dict 0

| arm | accuracy | per distinct text | tokens (mean) | cost/q | retr ms p50 / p95 | e2e ms p50 / p95 |
|---|---|---|---|---|---|---|
| naive | 0.626 | 0.708 | 1495 | $0.00106 | 138 / 227 | 2087 / 2561 |
| vfilter | 0.699 | 0.750 | 1422 | $0.00102 | 146 / 344 | 1966 / 2769 |
| vfilter-diff | 0.724 | 0.783 | 1428 | $0.00103 | 182 / 411 | 2093 / 2806 |
| graph | 0.724 | 0.783 | 1428 | $0.00103 | 1092 / 1942 | 2917 / 4040 |
| graph-dict | 0.724 | 0.783 | 1428 | $0.00103 | 146 / 281 | 2045 / 2629 |

## Accuracy by question type

| type | n | naive | vfilter | vfilter-diff | graph | graph-dict |
|---|---|---|---|---|---|---|
| Change Retrieval (e) | 26 | 0.808 | 1.000 | 1.000 | 1.000 | 1.000 |
| Change Retrieval (i) | 25 | 0.520 | 0.440 | 0.600 | 0.600 | 0.600 |
| Content Retrieval | 26 | 0.885 | 0.846 | 0.846 | 0.846 | 0.846 |
| Content Retrieval Complex | 24 | 0.750 | 0.750 | 0.708 | 0.708 | 0.708 |
| Version Listing & Inquiry | 38 | 0.263 | 0.526 | 0.526 | 0.526 | 0.526 |
| Version-Specific Content Retrieval | 24 | 0.708 | 0.708 | 0.750 | 0.750 | 0.750 |

## Paired differences (95% interval, group-cluster bootstrap, 10,000 resamples)

- vfilter minus naive: +0.074 [-0.037, +0.212] over 163 rows / 120 groups
- vfilter-diff minus naive: +0.098 [-0.008, +0.236] over 163 rows / 120 groups
- graph minus naive: +0.098 [-0.008, +0.236] over 163 rows / 120 groups
- graph-dict minus naive: +0.098 [-0.008, +0.236] over 163 rows / 120 groups
- H2' vfilter-diff minus vfilter on change types: +0.078 [-0.020, +0.189] over 51 rows / 48 groups
- H3' graph retrieves the same passages as graph-dict on 163/163 questions (100.0%)
- H3' graph retrieves the same passages as vfilter-diff on 163/163 questions (100.0%)

Total spend in this run (reader + judge, assumed prices): $0.8447
