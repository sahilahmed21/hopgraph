# C4. Graph retrieval packer

The core idea. SelfGraph supplies seeds and the subgraph; we order evidence by graph distance and pack it.

## Why it exists
SelfGraph's own passages are re-scored by BM25 against the question and zero-score ones are dropped (`retrieval.py:1360-1440`), so they behave like BM25. Experiment 1 confirmed a tie at equal tokens. `Subgraph` exposes no hop distance, so distance ordering must be ours.

## Responsibility
Given a question and a budget, return passages ranked by graph distance from the question's seed entities.

## Owned state
None. Reads the SelfGraph store and `corpus.jsonl`.

## Interface
```
GraphRetriever.retrieve(q, budget_tokens) -> Context   # arm "graph"
GraphDenseRetriever.retrieve(q, budget_tokens)         # arm "graph+dense"
```

## Flow
```mermaid
sequenceDiagram
  participant H as Harness
  participant P as Packer
  participant SG as SelfGraph
  participant C as corpus.jsonl
  H->>P: retrieve(q, budget)
  P->>SG: retrieve(q, seeds=embeddings, traversal=TBD)
  SG-->>P: Subgraph (entities, relations)
  P->>P: seeds = TBD; BFS hop distance over current relations
  P->>P: order relations by (min hop of endpoints, tie-break TBD), cap R_max
  par up to R_max relations
    P->>SG: relations.evidence(rel_id)
  end
  SG-->>P: Evidence (source_id)
  P->>C: source_id -> paragraph text
  P->>P: dedupe pids keeping the closest
  P->>H: pack(ordered, budget)
```

## Decisions
1. **SelfGraph for seeds and subgraph, own ordering.** Rejected: using `context_records` directly (the tie).
2. **Passages through evidence.** A paragraph enters because it supports a fact near the seeds, even with no word overlap with the question. This is what a vector index cannot do.
3. **Two arms, reported separately.**
   - `graph`: graph evidence only. Shows the graph's own contribution. Empty result is counted, not hidden.
   - `graph+dense`: graph evidence first, leftover budget filled by dense ranking. Likely headline arm.
4. **Bound evidence calls.** At most `R_max` relations, parallel, first evidence page only. Over HydraDB each call is a round trip; measure latency in S4.
5. **Only current relations** (`is_current`) are traversed.
6. **Bridge (`algo.MSpaths` via `run_cypher`) and temporal (`find_path(as_of)`) are optional.** `MSpaths` cannot filter `is_current` and `run_cypher` is unscoped, so they stay out of the core path.

## Failure handling
| Failure | Detection | Response |
|---|---|---|
| No seeds or empty subgraph | zero entities | `graph`: empty context, counted. `graph+dense`: dense only, flagged `fallback=true` |
| Hub entity floods the subgraph | relations over cap | cap at `R_max`, closest first |
| Evidence `source_id` not in corpus | missing key | skip, count; means ingest is broken |
| HydraDB timeout | timeout | error row; question excluded from paired stats in every arm |

## Acceptance test (S4 gate)
On the tuning split at equal tokens, `graph+dense` beats `hybrid` on all-gold recall by at least **TBD** points (5 was the earlier target). 2-, 3- and 4-hop shown separately. If it fails: adjust seeds or `R_max` once, then change the story (cost and latency, or the plain-store finding).

## Implemented (phase 3)
`proveit/graph_retriever.py`: `GraphRetriever` (arms `graph`, `graph+dense`) and `PlainStore` (control, arms `plain`, `plain+dense`).
- Seeds come from `retrieve(...).seeds` (`RetrievalSeed{id, score}`), verified. `retrieve(entity_ids=[...])` also works without an LLM.
- Hop distance: undirected multi-source BFS over `is_current` relations of the returned `Subgraph`. Tie-break: score of the seed the nearest endpoint came from, then relation id.
- Evidence: `relations.evidence(id, limit=3)` returns a `Page` with `.items` (`source_id`), verified. `source_id` maps to our corpus.
- The plain-store control reads `export_facts()` (entities and relations with `evidence[].source_id`, verified) and walks a Python dict with the same `order_relations`. Its seed rule is exact normalised name match on word boundaries.
- Tested on a real SelfGraph SQLite graph built from fixed facts: the second-hop paragraph (no words shared with the question, BM25 score 0) is retrieved at hop 1. Not yet measured on LLM-extracted graphs.

## TBD
- Gate threshold (S4) and whether the gate passes on LLM-extracted graphs. Not measured.
- BFS versus PPR (`strategy`), `depth`, `k`, `R_max` (defaults 3, 20, 30, untuned).
- Tie-break rule: current default is above; untuned.
- Seed tier: `embeddings` needs an embedder; `bm25` also works without one.
- Bridge step. Temporal slice.
