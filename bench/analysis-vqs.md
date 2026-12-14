# VersionQA-Software: two post-hoc analyses

Computed by `scripts/make_analysis.py` from recorded data. No model call, no judged answer, no score; nothing was tuned on these.

## 1. List questions: what text search returns

For each adjacent version pair with at least 5 change records, query BM25 with `what changed in <project> between <a> and <b>` over that project's change records.

| Project | Pairs | Mean changes per pair | BM25 top 10 finds | BM25 with room for the whole list finds |
|---|---|---|---|---|
| golang | 6 | 54.7 | 17% | 61% |
| kubernetes | 4 | 28.5 | 22% | 59% |
| nodejs | 9 | 281.9 | 4% | 72% |
| pandas | 4 | 78.0 | 10% | 62% |
| python | 7 | 202.3 | 8% | 80% |
| pytorch | 5 | 13.8 | 53% | 58% |
| ros2 | 3 | 15.3 | 50% | 69% |
| tensorrt-llm | 9 | 16.1 | 61% | 82% |

A metadata filter on project and version pair, and a graph walk over the change records, return 100% of every list by construction.
So this does not show an edge of the graph over a filter (the VersionQA test showed a tie). It shows that nearest-text search alone cannot answer a list question.

## 2. Scope: does the context hold a passage from the wrong project or version?

Test questions that name a project and a version, scored on the passages each arm put in context (any one wrong-scope passage counts). Loose by design.

| Arm | Questions | Context holds a wrong-scope passage |
|---|---|---|
| graph | 243 | 9.9% |
| graph-dict | 243 | 9.9% |
| hybrid | 244 | 99.6% |
| naive | 244 | 100.0% |
| vfilter | 244 | 9.8% |
| vfilter-diff | 243 | 9.9% |

The graph and filter arms are not at zero. Most are Change Retrieval (e) questions that name one project and one version (checked once by hand on 14 Dec: 24 of 24 for the graph arm). That is consistent with those arms adding the earlier version's passage to show a change, but I have not confirmed it passage by passage.
