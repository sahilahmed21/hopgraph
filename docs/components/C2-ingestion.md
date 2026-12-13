# C2. Data freeze and ingestion

## Responsibility
Freeze the question set and corpus, then build the SelfGraph graph once and snapshot it. SelfGraph extraction and insert are used as is.

## Owned state
- `data/questions.jsonl`: id, question, answer, aliases, gold pids, hop count, split.
- `data/corpus.jsonl`: pid, title, text.
- `snapshots/graph.jsonl` (SelfGraph export).
- `ingest_log`: pid, status, error.

## Interface
```
make data     # build questions.jsonl, corpus.jsonl, record hashes
make ingest   # insert corpus into SelfGraph, export snapshot (or import it)
```
Corpus ingest unit: `insert.text(f"{title}. {paragraph_text}", source_id=pid)`.

## Decisions
1. **Corpus is the de-duplicated union** of the 20 paragraphs per question across the chosen set; `pid = sha1(title + "\n" + text)[:16]`. Keeps the MuSiQue distractor setting; every arm sees the same text. Rejected: one graph per question (unrealistic, no cross-question noise).
2. **`source_id = pid`.** Evidence maps back to paragraph text through `corpus.jsonl`. This replaces a chunk-read API, which does not exist. Rejected: Cypher reads of Chunk nodes (unscoped, depends on internals).
3. **Extraction uses LLM tier, entities and relations passes only** (`llm_tasks` disables preferences and decisions). Regex tier dropped: it produced junk entities (executed).
4. **Concurrent inserts through a semaphore.** LLM calls overlap, the store serialises writes (matches HydraDB one-writer rule).
5. **Extract once on SQLiteStore, import the snapshot into HydraDB for final runs.** Extraction is the only expensive step. Trade-off: depends on snapshot import into HydraDB working (checked in S0).
6. **Resume via `ingest_log`.** A pid is logged after `insert.text` returns. Gap: crash between commit and log write re-inserts one pid. **Verified (S2 probe, SQLiteStore, fixed facts):** re-inserting the same `source_id` and text leaves snapshot row counts unchanged. Not yet checked with nondeterministic LLM extraction or on HydraDB.

## Measured so far (executed, regex tier)
Insert time per 100 paragraphs rose 4.8, 8.3, 13.4, 17.6, 22.7 s; 76 s for 535 paragraphs. With the LLM tier, about 2 calls and 272 input tokens per call per paragraph (fake-LLM measurement). Output tokens not measured.

## Failure handling
| Failure | Response |
|---|---|
| LLM error on one paragraph | Mark pid failed, continue, rerun only failures |
| Low extraction coverage | Report entities per paragraph and paragraphs with no relations |
| HydraDB write lease (10 s) lapses | Keep transactions small |
| Gold pid missing from corpus | Fail `make data` |

## Acceptance test
Ingest the tuning set twice with a warm cache: identical snapshot hash. Every corpus pid has a Source.

## TBD
- Number of questions (tuning and eval).
- Dev versus test split. Test labels are hidden; the organisers must say which split is acceptable.
- MuSiQue licence (HF card shows none).
- Extraction model.
- Whether embedding seeds are computed at ingest or lazily (SelfGraph is lazy).
- HydraDB host (Linux VM; local WSL/Docker is broken).
