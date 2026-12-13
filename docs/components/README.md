# Component designs

One design doc per component. Each states responsibility, owned state, interface, decisions, failure handling, an acceptance test and an explicit **TBD** list. TBD means "not decided yet"; nothing in a TBD list should be assumed.

| Doc | Component | Build stage |
|---|---|---|
| [C1-gateway.md](C1-gateway.md) | LLM and embedding gateway | S1 |
| [C2-ingestion.md](C2-ingestion.md) | Data freeze and SelfGraph ingestion | S1-S2 |
| [C3-baselines.md](C3-baselines.md) | Baseline retrievers and plain-store control | S3 |
| [C4-graph-packer.md](C4-graph-packer.md) | Graph retrieval packer (the core idea) | S4 |
| [C5-eval-harness.md](C5-eval-harness.md) | Eval harness, statistics, `make eval` | S3-S5 |

Related: [ARCHITECTURE.md](../ARCHITECTURE.md), [DESIGN.md](../DESIGN.md), [RESEARCH.md](../RESEARCH.md).

## Shared contract

Every retriever arm implements one interface, and one shared packer enforces the token budget. No arm packs its own context.

```
Retriever.retrieve(q: Question, budget_tokens: int) -> Context
Context = {passages: [(pid, text, score, why)], tokens, latency_ms, trace}
pack(ordered_passages, budget_tokens) -> Context
```

`pid` is the single join key across all components: `source_id` in SelfGraph = `pid` in `corpus.jsonl` = `pid` in results.

## Data flow

```mermaid
flowchart LR
  D[C2 data: questions.jsonl + corpus.jsonl] --> I[C2 ingest: SelfGraph insert]
  G[C1 gateway: LLM / Embedder / cache / ledger] --> I
  I --> S[(SelfGraph store: SQLite dev, HydraDB final)]
  I --> SN[snapshot.jsonl]
  D --> B[C3 baselines]
  S --> P[C4 graph packer]
  D --> P
  B --> PK[shared pack budget]
  P --> PK
  PK --> E[C5 harness: reader, score, stats]
  G --> E
  E --> R[(results.sqlite + manifest)]
```

## Verified facts these designs rely on

| Fact | Source |
|---|---|
| `relations.evidence(id) -> Page[Evidence{source_id, source_version, chunk_id, quote, start_offset, end_offset, confidence}]` | `selfgraph/resources/relations.py:253`, `models.py:452` |
| `Subgraph` has only entities, relations, preferences, decisions; no hop distance | `models.py:1215` |
| No API to read chunk text; map `source_id` to our own corpus instead | grep of client and resources |
| SelfGraph `retrieve` re-scores passages by BM25 against the question | `retrieval.py:1360-1440` |
| Extraction runs before the write transaction, so concurrent inserts overlap LLM calls | `insert.py:236` |
| `run_cypher` is raw and unscoped | `client.py:662` |
| HydraDB: one write at a time per database, 10 s lease | `stores/hydradb.py` |
| litellm import blocked by Windows Application Control, so REST clients only | executed |
| Experiment 1 (N=30, regex extraction): SelfGraph ties BM25 at equal token budget | `exp/run30b.txt` |
