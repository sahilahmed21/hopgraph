# Load: graph retrieval on HydraDB at 1, 4, 8 and 16 questions in flight

Replay of `w2-eval-1` (500 2Wiki questions) against one HydraDB graph-node in Docker on a 16-thread laptop (WSL2), shared
with the live demo. Reader answers come from the cache, so the timings are retrieval only. Rerun: `make load READER=... EMBEDDER=...`.

| run | arm | answered | errors | retrieval p50 ms | p95 ms | max ms | mean F1 |
|---|---|---|---|---|---|---|---|
| w2-latency-c1 | dense | 496 | 4 | 10 | 14 | 49 | 0.528 |
| w2-latency-c1 | dsge | 499 | 1 | 162 | 289 | 579 | 0.592 |
| w2-load-c4 | dense | 496 | 4 | 15 | 32 | 110 | 0.528 |
| w2-load-c4 | dsge | 499 | 1 | 715 | 1331 | 2164 | 0.592 |
| w2-load-c8 | dense | 496 | 4 | 17 | 50 | 118 | 0.528 |
| w2-load-c8 | dsge | 499 | 1 | 1632 | 2546 | 5974 | 0.592 |
| w2-load-c16 | dense | 496 | 4 | 16 | 36 | 133 | 0.528 |
| w2-load-c16 | dsge | 499 | 1 | 3165 | 3994 | 5349 | 0.592 |

The errors are the same stored content-filter refusals as in the eval report (4 for dense, 1 for DSGE), not load failures.
No query failed at any level, and accuracy is identical at every level.

**What limits it.** Each DSGE retrieval sends about 66 indexed equality lookups to HydraDB: one per seed passage (5) and
one per entity those seeds mention (about 61 on average). A single lookup takes 3.4 ms alone, and the node serves about
650 to 800 lookups per second at 4 to 16 concurrent clients. That caps one node at about 4 retrievals per second, so
beyond one question in flight the latency grows in proportion to the queue. Batching would help: `target_id IN [...]` is fast on HydraDB (12 to 16 ms for 4 ids; only `source_id IN` scans, `docs/RESEARCH.md` section 12), so the 61 entity lookups could become one query. It is not done because the frozen method caps each entity's lookup with `LIMIT`, and a batched query would change which passages a hub entity returns; changing the measured method needs a new pre-registered run. A per-entity read cache would remove
only about 40% of lookups on this workload (59% of entity lookups are unique). The public demo is rate limited to 30
questions per minute (0.5 per second), well under capacity.
