# C3. Baselines and plain-store control

## Responsibility
The comparisons the graph must beat. All run on `corpus.jsonl` with the same shared packer and the same token budget.

## Owned state
- Dense vector cache (embeddings per pid, stored via the C1 cache).
- BM25 index (rebuilt in memory, cheap).

## Arms
| Arm | Status | Notes |
|---|---|---|
| closed-book | required | Reader with no context; detects memorisation |
| bm25 | required | `rank-bm25` |
| dense | required | C1 embeddings, cosine top-k |
| hybrid | required | RRF (k=60) of BM25 and dense. **The bar to beat** |
| hybrid + rerank | TBD | Only if affordable; else state it was left out |
| plain-store | required | Exported facts in a Python dict, looked up by question entities. Shows whether graph structure matters or only extraction |

## Decisions
1. **Baselines get the same tuning effort as the graph arm**, on the tuning split only, settings logged. Rejected: weak defaults, which judges see through.
2. **Shared packer, shared budget.** The earlier unfair comparison (SelfGraph 420 tokens vs BM25 956) is the reason. At equal size the two tied (executed).
3. **No silent fallback.** If an arm's dependency fails (for example embedding API), the arm errors; it does not quietly become BM25.

## Failure handling
| Failure | Response |
|---|---|
| Dense index missing | Rebuild from the embedding cache |
| Embedding API error | Arm errors for that question; excluded from paired stats in all arms |

## Acceptance test
Superseded: run30b used a 535-paragraph pooled corpus, so it cannot be reproduced on the 3,304-paragraph corpus. Measured instead (BM25, whole corpus, budget 1,000 tokens at chars/4, `make recall`): tune split recall 0.438, all-gold 0.100 (2-hop 0.217, 3-hop 0, 4-hop 0); eval split recall 0.500, all-gold 0.167. The 3- and 4-hop all-gold rates are the headroom a graph arm must show.

## TBD
- Token budget (single value or a sweep of 2 or 3).
- Dense top-k and chunking.
- Whether a reranker is used and which.
- Plain-store lookup rule (exact name match versus embedding match).
