# VersionQA-Software report: vqs-test-1

Questions answered by every arm: 706. Rows with errors dropped from pairing: naive 0, hybrid 0, vfilter 0, vfilter-diff 0, graph 0, graph-dict 0

| arm | accuracy | per distinct text | tokens (mean) | cost/q | retr ms p50 / p95 | e2e ms p50 / p95 |
|---|---|---|---|---|---|---|
| naive | 0.636 | 0.683 | 1495 | $0.00109 | 128 / 251 | 2058 / 2981 |
| hybrid | 0.659 | 0.697 | 1475 | $0.00104 | 162 / 322 | 2096 / 3638 |
| vfilter | 0.810 | 0.772 | 1443 | $0.00106 | 153 / 292 | 2076 / 3190 |
| vfilter-diff | 0.826 | 0.801 | 1453 | $0.00108 | 188 / 379 | 2122 / 3107 |
| graph | 0.826 | 0.801 | 1453 | $0.00108 | 1772 / 2819 | 3718 / 5453 |
| graph-dict | 0.826 | 0.801 | 1453 | $0.00108 | 162 / 302 | 2081 / 3001 |

## Accuracy by question type

| type | n | naive | hybrid | vfilter | vfilter-diff | graph | graph-dict |
|---|---|---|---|---|---|---|---|
| Change Retrieval (e) | 123 | 0.715 | 0.862 | 0.976 | 0.976 | 0.976 | 0.976 |
| Change Retrieval (i) | 118 | 0.559 | 0.610 | 0.636 | 0.814 | 0.814 | 0.814 |
| Content Retrieval | 124 | 0.919 | 0.815 | 0.887 | 0.871 | 0.871 | 0.871 |
| Content Retrieval Complex | 115 | 0.739 | 0.670 | 0.713 | 0.687 | 0.687 | 0.687 |
| Version Listing & Inquiry | 107 | 0.140 | 0.280 | 0.907 | 0.869 | 0.869 | 0.869 |
| Version-Specific Content Retrieval | 119 | 0.681 | 0.664 | 0.739 | 0.731 | 0.731 | 0.731 |

## Paired differences (95% interval, group-cluster bootstrap, 10,000 resamples)

- hybrid minus naive: +0.023 [-0.025, +0.079] over 706 rows / 508 groups
- vfilter minus naive: +0.174 [+0.096, +0.258] over 706 rows / 508 groups
- vfilter-diff minus naive: +0.190 [+0.112, +0.272] over 706 rows / 508 groups
- graph minus naive: +0.190 [+0.112, +0.272] over 706 rows / 508 groups
- graph-dict minus naive: +0.190 [+0.112, +0.272] over 706 rows / 508 groups
- H2' vfilter-diff minus vfilter on change types: +0.087 [+0.039, +0.139] over 241 rows / 196 groups
- H3' graph retrieves the same passages as graph-dict on 706/706 questions (100.0%)
- H3' graph retrieves the same passages as vfilter-diff on 706/706 questions (100.0%)

Total spend in this run (reader + judge, assumed prices): $4.5405
