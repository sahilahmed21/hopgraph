# Prove It: architecture (phase 2: product, fixed graph arm, final evaluation)

Date: 2026-12-13, about 13:45 IST. Deadline: 2026-12-15 09:00 IST (about 43 hours left).
Companions: [RESEARCH.md](RESEARCH.md) (evidence; sections 11 and 12 drive this revision), [DESIGN.md](DESIGN.md) (phase-1 decisions), [components/](components/README.md) (C1 to C5).
Labels used below: **Built** (code and tests exist), **Measured** (we ran it), **Proposed** (not built; as of 15 December 2026 every component below is built, except the deploy row, which was superseded), **To validate** (an assumption with a named check).

## 1. Executive summary

The submission rules now require five things: a deployed product people can use, a benchmark folder that reproduces every number, a technical walkthrough video, a launch video and an open-source repo. They also disqualify overtuning. Phase 1 built the benchmark side (data, gateway, baselines, harness, full LLM graph in SQLite and HydraDB). The graph arm as designed lost: on the 50 tune questions it scored 0.120 all-gold recall at 1,000 tokens against dense 0.380.

Diagnosis (Measured, RESEARCH 11): graph-first packing with 20 entity seeds floods the budget; only about 1/3 of gold passage pairs share an extracted entity, so the graph cannot be the primary retriever. A dense-seeded, question-gated expansion over the same graph raised all-gold from 0.42 to between 0.44 and 0.54 on tune in a scratch experiment.

Direction:
1. Replace the graph arm with **dense-seeded graph expansion (DSGE)**. The top 5 dense passages are seeds. HydraDB is asked which entities they mention and which other passages mention those entities. Neighbours are re-scored by seed similarity times their own similarity to the question. The output carries the path (seed passage, shared entity, added passage), so every answer can show why a passage was pulled in.
2. Run the same algorithm against an in-memory dict built from the same evidence rows. This is the **plain-store control**: it shows what the graph data model contributes and what HydraDB costs in latency.
3. Freeze the DSGE settings with a grid declared before the run, chosen on tune only. Then run the eval split once with the reader LLM and report accuracy, cost per question and latency per question with paired confidence intervals.
4. Ship a thin product: a FastAPI service and one static page on a single Linux VM with HydraDB. It answers a question with RAG and with the graph side by side, and shows the path and sources.
5. Make `make eval` replay every number from shipped artifacts at $0. `FRESH=1` reruns against the providers.

## 2. Existing system (verified 2026-12-13)

| Part | Status | Facts that matter for this phase |
|---|---|---|
| Data (`proveit/data.py`) | Built, tested | 200 answerable MuSiQue dev questions (50 tune, 150 eval, seed 0), 3,304 paragraphs, hashes in `data/manifest.json` |
| C1 gateway (`proveit/gateway/`) | Built, tested | Content-addressed cache (`cache/`, 34,831 files, 926 MB, one JSON file per call or per embedded text), ledger `llm_calls`, replay, live and fresh modes, spend cap, backoff. `embed(..., persist=False)` skips the per-text cache |
| C2 ingest (`proveit/ingest.py`) | Built, run | 3,302 of 3,304 paragraphs extracted with Azure (2 refused by the content filter; baselines still see them). $4.71 at assumed prices. SQLite `results/graph.sqlite` (114 MB) and HydraDB namespace `full` hold identical entities (35,749) and relations (27,488) |
| C3 baselines (`proveit/retrievers.py`) | Built, tested | BM25, dense (in-memory numpy, 3,302 x 1,536), hybrid (RRF k=60) |
| C4 graph packer (`proveit/graph_retriever.py`) | Built, tested, **lost the gate** | Entity-seeded BFS, graph evidence first. `EntitySeeder` (numpy float16, `results/graph-gate.entities.npz`, 101 MB) replaced SelfGraph's embedding seeds, which ran out of memory at 35k entities |
| C5 harness (`proveit/harness.py`, `metrics.py`, `report.py`) | Built, tested | Shared packer, EM/F1, evidence recall, paired bootstrap, McNemar. Reader eval never run on the full corpus |
| CLI (`proveit/__main__.py`) | Built | `data`, `ingest`, `recall`, `eval`, `facts`, `gate` |
| HydraDB (`deploy/docker-compose.yml`) | Running locally | 0.5.0, one node, volume `deploy_hydra-data` 298 MB, bearer token `deploy/token.txt` |
| Tests | 53 passed, 2 skipped (live HydraDB tests need env) | |
| Product, deployment, README, licence, videos | None | |

Measured HydraDB behaviour that shapes the design (this session, local node, namespace `full`, through `SelfGraph.run_cypher`):
- SelfGraph stores the namespace as node property `ns` and the string id as `sid`; node `id` is an integer surrogate. Raw Cypher is not namespace-scoped, so every query must add `AND NOT v.ns <> 'full'` (the form SelfGraph itself uses, `stores/hydradb.py:_same`).
- `Evidence` nodes carry `source_id` (our pid) and `target_id` (an entity id or a relation id). The `full` namespace holds 72,591 of them.
- `MATCH (v:Evidence) WHERE v.source_id = '<pid>' AND NOT v.ns <> 'full' RETURN v.target_id`: 34 to 37 ms.
- The same with `source_id IN [5 pids]`: 8.4 to 8.8 s, which is a scan. **Use one equality query per pid, run concurrently, never `IN` on `source_id`.**
- `target_id IN [4 ids]`: 12 to 16 ms. `Entity` by `sid` equality: 4 to 7 ms, and it returns `source_count`.
- Unsupported: `RETURN v` (whole node), map literals with list values, `count(v)` (use `count(*)`).
- Bulk paths are slow: `import_snapshot` of the full 166k-row snapshot fails on the 10 s write lease; `export_facts` takes about 29 minutes. The working restore path is cached-extraction replay into HydraDB (18 minutes, $0).

## 3. Requirements for this phase

Mandatory (from the rules):
- R1 Graph on HydraDB, built by SelfGraph. Final graph numbers read from HydraDB, not SQLite.
- R2 Public benchmark with gold answers and a split we never tune on. Same text and same reader LLM for every arm.
- R3 Accuracy (EM/F1), cost per question and latency per question, for RAG and graph.
- R4 `make eval` reruns every number.
- R5 Deployed site where a user asks questions and sees the answer, path and sources.
- R6 Benchmark folder in the repo; open-source repo with licence.
- R7 Walkthrough video (owner on camera, own voice) and launch video. Owner work; the system only has to be demo-ready.
- R8 No overtuning: settings are chosen on tune by a declared procedure and eval runs once.

Optional: temporal "fact stopped being true" demo slice, upload-your-own-documents, `algo.MSpaths` bridge, SelfGraph OSS PR, X article.

Not known: expected demo traffic (assume a handful of judges, under 1 request per second), demo budget (assume $5 cap), host (section 11).

## 4. Recommended architecture

```mermaid
flowchart LR
    subgraph Offline["Offline, once (Built)"]
        D["MuSiQue sample + corpus.jsonl"] --> I["Ingest: SelfGraph insert.text, Azure extraction"]
        I --> C[("cache/ extraction + embeddings")]
        I --> H[("HydraDB namespace full")]
        D --> V["dense vectors (cache)"]
    end
    subgraph Core["proveit core (shared by eval and API)"]
        R1["Dense / BM25 / Hybrid (Built)"]
        G["DSGE retriever (Built)"]
        X["GraphIndex port (Built)"]
        XH["HydraIndex: run_cypher on HydraDB"]
        XD["DictIndex: same Evidence rows in memory (plain control)"]
        P["shared pack() (Built)"]
        RD["Reader via Gateway (Built)"]
        G --> R1
        G --> X
        X --> XH
        X --> XD
    end
    H --> XH
    C --> RD
    subgraph Bench["bench: make eval"]
        E["harness: arms x questions, Results table, report"]
    end
    subgraph Product["product: one VM, docker compose"]
        A["FastAPI /api/ask"] --> UI["static page: RAG vs Graph, path, sources"]
        CD["Caddy TLS"] --> A
    end
    Core --> E
    Core --> A
    H -. same snapshot .- HV[("HydraDB on VM")]
```

| Component | Responsibility | Owns state | Notes |
|---|---|---|---|
| Gateway C1 (Keep) | Every LLM and embedding call; cache, ledger, spend cap, backoff | `cache/`, `llm_calls` | Unchanged |
| Ingest C2 (Keep) | Build the graph; replay from cache into any store | `ingest_log` | Also the VM restore path |
| Baselines C3 (Keep) | BM25, dense, hybrid | Dense matrix in memory | Dense also feeds DSGE seeds |
| GraphIndex port (Built) | Three lookups: entities of a passage, passages of an entity, entity degree | None | Two backends, same contract |
| HydraIndex (Built) | Implements the port with `run_cypher` equality queries, concurrent, namespace-scoped | None (reads HydraDB) | The graph work happens in HydraDB |
| DictIndex (Built) | Implements the port from `Evidence` rows of the same snapshot | In-memory dicts | Plain-store control |
| DSGE retriever (Built, replaces C4 as the headline graph arm) | Seeds, expansion, gating, ordering, path trace | None | Pure function of dense ranking plus GraphIndex answers |
| Old C4 + EntitySeeder (Keep as ablation) | "Entity-seeded, graph-first" row in the report | npz | Shows the failed design honestly |
| Harness C5 (Extend) | Reader eval on HydraDB-backed arms, latency p50/p95, cost per question | `answers`, report | Add the declared tune grid and freeze file |
| Demo API (Built) | Serve one question to RAG and DSGE, return answers, passages, path, timings, cost | None besides gateway cache and ledger | Read-only on HydraDB |
| Demo page (Built) | One static HTML file, no build step | None | Served by the API |
| Deploy (Superseded: Render free plan, `render.yaml`) | originally docker compose (hydradb, api, caddy on one Linux VM); now a Render container that runs HydraDB and the API together | HydraDB volume | Restored from local volume tarball or by replay |

## 5. Core design decisions

| # | Decision | Why | Trade-off | Alternative rejected | Evidence |
|---|---|---|---|---|---|
| D1 | Headline graph arm is DSGE (dense seeds, graph expansion, question gate) | Graph-first lost badly; gated expansion was the only variant that beat dense on tune; same pattern in a public MuSiQue study | The graph is an add-on to dense, not a replacement; the story must say so | Keep tuning the entity-seeded arm; PPR over the full graph (not supported natively, more code) | RESEARCH 11; gate log `results/gate-seeder-1.log` |
| D2 | Use `Evidence` mentions (`target_id` entity) as the passage-entity link | It is SelfGraph's own record of which passage mentions which entity; indexed on HydraDB; includes entities with no relation | Different from the relation-endpoint map used in the scratch experiment, so the tune result must be re-measured | Relation endpoints only (misses mention-only entities) | Section 2 measurements |
| D3 | GraphIndex port with HydraDB and dict backends; the dict backend is the plain-store control | Same algorithm, same data, different store: isolates what HydraDB adds (expected: same accuracy, more latency). Answers the judges' question honestly | The control will likely tie the graph on accuracy; we report it | A control with a different algorithm (unfair, uninformative) | DESIGN D5; DecisionGraph and Baton READMEs |
| D4 | One equality query per id, concurrent, namespace filter on every query | `IN` on `source_id` scans (8.5 s); equality seeks (35 ms) | More round trips (about 5 + up to 75 per question) | `IN` lists; `export_facts` cache (29 min) | Section 2 measurements |
| D5 | Declared grid, chosen on tune, frozen in `bench/frozen.json` before eval | Disqualification for overtuning; makes the choice auditable | No further tuning after eval is seen | Ad-hoc tuning | Rules |
| D6 | Grid: seeds S in {3, 5}; lambda in {0.3, 0.6, 1.0}; hub cap H in {10, 30}; gate on (12 settings). Selection metric: tune all-gold at 1,000 tokens; ties go to the smaller S, then smaller lambda | Matches the scratch experiment; ungated variants never helped and are dropped | Small tune set (50): the chosen setting may not be the best on eval | Larger grid (more overfitting) | RESEARCH 11 |
| D7 | Final graph arms read HydraDB namespace `full`; SQLite only for development | R1 | Slower; latency is reported as it is | SQLite numbers in the headline | Rules |
| D8 | Product = read-only side-by-side Q&A over the benchmark corpus, with sample questions from tune and the option to type any question | R5 with the least moving parts; no live writes, so no write-lease or extraction cost in the demo | No upload-your-own-documents at launch | Live upload (write lease, extraction cost, abuse) | Section 2 |
| D9 | Demo reader calls are cached and capped (global $5 spend cap, per-IP rate limit) | Public endpoint spends the owner's Azure money | A capped demo stops answering new questions when the cap is hit; cached sample questions still work | No cap | C1 spend cap exists |
| D10 | `make eval` = replay from shipped artifacts; `FRESH=1` = live | R4 at $0 for judges; live path for anyone with keys | Large artifacts (section 7) must be hosted as release assets | Commit cache to git (926 MB) | Measured sizes |
| D11 | One Linux VM, docker compose (HydraDB, API, Caddy) | HydraDB needs Docker and a volume; one box is enough for judge traffic; doubles as the Linux check for `make eval` | Single point of failure; acceptable for a demo | Free PaaS (no persistent Docker volume for HydraDB) | DESIGN D13 |
| D12 | Pitch the tool to research and intelligence analysts ("who is connected to whom, with sources"); MuSiQue is the fair benchmark for that multi-hop pattern | The challenge lists news and intel ("who is connected to whom") and research Q&A; MuSiQue's entity bridges match it; no new ingest needed | Weaker buyer story than legal; no domain-specific benchmark | Switch to a legal or medical benchmark now (new ingest, new harness work, 43 hours left) | Rules; RESEARCH 7 and 8 |

## 6. Interfaces

### 6.1 GraphIndex (internal, final now)
```
class GraphIndex(Protocol):
    async def mentions(self, pids: list[str]) -> dict[str, list[str]]       # pid -> entity ids it mentions (relation ids dropped)
    async def passages(self, eids: list[str], cap: int) -> dict[str, list[str] | None]  # eid -> pids; None if more than cap (hub)
```
- Both backends must return identical answers for the same data (a test compares them on the pilot graph).
- HydraIndex: `mentions` runs one `source_id = $pid` query per pid; `passages` runs one `target_id = $eid` query per eid with `LIMIT cap+1` (**to validate** that `LIMIT` is accepted; else use `Entity.source_count` from the `sid` lookup to skip hubs before fetching). Concurrency limit 16 per question. Errors raise; the harness records an error row and excludes the question from paired stats in every arm (existing rule).
- Literals: ids are inserted as Cypher string literals after validation against `^[a-z0-9:_.\-]+$` (pids are hex; entity ids are SelfGraph slugs). Anything else raises. This is the trust boundary, because the demo never puts user text into Cypher; only ids that came from our own corpus and graph.

### 6.2 DSGE retriever (internal, final now)
```
DSGE(dense: Dense, index: GraphIndex, seeds=S, lam=λ, hub_cap=H, name)
retrieve(question, budget_tokens) -> Context
```
1. `ranked = dense.ranked(question)` (all passages, similarity `sim`).
2. Seeds = top S pids.
3. `ents = index.mentions(seeds)`; `nbrs = index.passages(all ents, cap=H)` (hubs skipped).
4. For each passage p reached from seed s through entity e: `boost[p] = max(boost[p], sim[s] * sim[p])`, keep the arg-max `(s, e)` as `why`.
5. `score[p] = sim[p] + λ * boost[p]`; order by score, tie-break by pid; `pack(ordered, budget_tokens)`.
6. Trace: seeds, entities used, hubs skipped, the path per added passage (`seed pid, entity, pid`), and backend latency.
Invariant: with λ = 0 the output equals the dense arm (test).

### 6.3 Demo HTTP API (final now)
- `POST /api/ask` body `{"question": str}`; 3 to 300 characters after trimming, else 422.
  Response `{"question", "rag": Arm, "graph": Arm, "cost_usd", "cached": bool}` where `Arm = {"answer", "passages": [{"pid", "title", "text", "why"}], "path": [{"seed_pid", "entity", "pid"}], "retrieval_ms", "reader_ms"}`. `rag` is the dense arm (the strongest baseline on tune); `path` is empty for RAG.
  Errors: 429 per-IP limit (10 per minute) or demo budget exhausted; 503 HydraDB or provider unavailable for the graph side (RAG side still returned when it succeeded; the failed side carries `"error"`); 504 after 45 s. Idempotent by content: the reader cache makes a repeated question free and identical.
- `GET /api/examples`: 10 fixed tune questions with gold answers (never eval questions, so the demo cannot leak eval tuning).
- `GET /healthz`: 200 when HydraDB `/readyz` is 200 and the dense matrix is loaded.
- No auth. Keys only in server env. No user text reaches Cypher (only to the embedder and reader).

### 6.4 Bench CLI and Makefile (final now)
- `make eval`: restore check (HydraDB namespace `full` holds 35,749 entities, else stop with the restore command), then `proveit eval --mode replay --split eval --arms closed,bm25,dense,hybrid,dsge,dsge-dict,graph-entity` and the report. Fails on any cache miss instead of calling a provider.
- `make tune`: runs the declared grid on tune and writes `bench/frozen.json` and `bench/tune-grid.md`.
- `make restore`: replays cached extraction into HydraDB (`proveit ingest --hydra-uri ... --mode replay`).
- `FRESH=1` on any target switches the gateway to live and requires the Azure env.

## 7. Storage

No schema change to SelfGraph or HydraDB. Changes are files:

| Artifact | Owner | Authoritative? | Size | Where |
|---|---|---|---|---|
| `data/questions.jsonl`, `corpus.jsonl`, `manifest.json` | data | Yes (hash-checked) | small | regenerated by `make data` from HF; manifest in git |
| Extraction cache (chat responses of ingest) | gateway | Yes for the graph | subset of 926 MB, **to measure** | release asset (compressed) |
| Embedding cache (passages, questions) | gateway | Derived | subset, **to measure** | release asset |
| Reader cache for eval runs | gateway | Yes for reported answers | small | release asset |
| HydraDB volume tarball | deploy | Derived (from replay) | 298 MB uncompressed | release asset; VM restore shortcut (**to validate** same image restores it) |
| `bench/frozen.json`, `bench/tune-grid.md` | harness | Yes for settings | tiny | git |
| `results/answers` (Results table), report markdown | harness | Derived | small | report in git, DB as release asset |
| Demo gateway cache and ledger | API | Derived | small | VM volume |

Rules: the extraction cache is the single source of truth for the graph (the snapshot import path is broken at this size). Nothing reported comes from SQLite. Do not delete `cache/`, `results/graph.sqlite` or the backup in `.t3/backups/proveit-extraction-20261213-0510`.

## 8. Reuse versus redesign

| Item | Verdict | Reason |
|---|---|---|
| Gateway, ingest, data, baselines, pack, metrics, report | KEEP | Tested and used as is |
| Harness | EXTEND | Arms from HydraDB, latency percentiles per arm, cost per question, frozen settings |
| `GraphRetriever` (entity-seeded, graph-first) | KEEP as ablation | Honest record of the failed design; no further tuning |
| `EntitySeeder` | KEEP for the ablation only | Not on the demo path |
| `PlainStore` (old dict walk) | REMOVE from the headline | Replaced by DSGE over DictIndex, which is a fair control for the new arm |
| `gate` command | KEEP | Retrieval-only check, now with `dsge` and `dsge-dict` arms |
| SelfGraph `retrieve` | Not used on the headline path | DSGE needs only Evidence lookups |
| `algo.MSpaths` bridge | Dropped from required | No measured benefit; time is short |

## 9. Failure handling

| Failure | Effect | Detection | Response | Residual risk |
|---|---|---|---|---|
| Cypher `IN` or unscoped query slipped in | 8 s scans or rows from other namespaces | Unit test on query strings; HydraIndex vs DictIndex parity test | Only equality, always `ns` filter | Low |
| HydraDB down or slow during eval | Error rows | Harness counts errors per arm | Question excluded from all arms; rerun resumes by `(run_id, qid, arm)` | Report shows the count |
| HydraDB down in demo | Graph side fails | `/healthz` | 503 for graph side with RAG still shown; compose `restart: unless-stopped` | Judge may hit it during a restart |
| Provider 429 or content filter | Slow or failed answer | Gateway | Backoff; content filter returns an error to the UI | Some questions cannot be answered |
| Demo spend overrun or abuse | Money | Gateway ledger | Global cap, per-IP rate limit, cache | Cap stops the demo for new questions |
| Cache miss in `make eval` | Would call a provider | Replay mode raises `CacheMiss` | Stop with a message naming the missing artifact | None |
| VM restore by tarball fails | No graph on VM | Entity count check | Fall back to replay restore (18 min) | Time |
| Overtuning accusation | Disqualification | Judges read `bench/tune-grid.md` | Grid declared in this file before running; eval run once; every tune setting published | None if followed |
| Eval shows no gain | Weak engineering score | Report | Publish as measured, with per-hop split and the control; lead the pitch with path and sources | Real |
| T3 server restart kills long jobs | Lost runs | Missing output | Run long jobs detached (`nohup` or `Start-Process`), resumable by key | Low |

Security: keys only in the server env and the secure-card files, never in the repo or logs. Cypher literals are validated ids from our own data. The page renders passage text as text, not HTML (escape everything). Rate limit and spend cap on the public endpoint.

## 10. Implementation plan (dependency order, highest risk first)

| Stage | Objective | Acceptance |
|---|---|---|
| P1 GraphIndex + DSGE (about 3 h) | HydraIndex, DictIndex, DSGE retriever, tests (parity of backends on pilot graph; λ=0 equals dense; ns filter present; id validation) | Tests green; per-question HydraDB retrieval p50 under 1 s on 5 tune questions (**to validate**; if not, cut entity fan-out) |
| P2 Declared tune grid (about 1 h, $0) | `make tune`: 12 settings on tune with HydraIndex; write `frozen.json` and the full grid table | DSGE beats dense on tune all-gold; if no setting does, stop and write the negative result into the pitch |
| P3 Reader eval on tune (about 1 h, about $0.30) | closed, bm25, dense, hybrid, dsge, dsge-dict, graph-entity with the Azure reader | EM/F1, cost and latency per arm on tune |
| P4 Final eval, once (about 2 h, about $1) | Same arms on the 150 eval questions with the frozen setting | Report with paired CIs, McNemar, per-hop split, latency p50/p95, cost per question |
| P5 Demo API and page (about 4 h) | `/api/ask`, `/api/examples`, `/healthz`, static page | Local: an example question shows both answers, path and sources in under 10 s |
| P6 Deploy (about 3 h) | VM, compose with HydraDB, API and Caddy; restore graph; env secrets | Public HTTPS URL answers an example; `make eval` passes on the VM in replay mode |
| P7 Repo packaging (about 2 h) | README (results table, how to rerun, costs), licence, pinned deps, `bench/` folder, release assets | Fresh clone + release assets + `make eval` reproduces the report |
| P8 Owner work | Walkthrough video (own face and voice), launch video, X article, SelfGraph PR | Submitted before 2026-12-15 09:00 IST |
| Optional | Temporal slice ("stopped being true") in a separate namespace; MSpaths bridge | Only after P7 |

## 11. Open decisions

1. Demo host: the owner's Azure subscription (one small Linux VM) or another provider. Needs the owner's choice and access; it decides P6.
2. Pitch audience: research and intelligence analysts (D12, recommended) or a legal framing.
3. Licences: MuSiQue licence still unchecked; repo licence (MIT or Apache-2.0) to pick.

## 12. Readiness

READY WITH BOUNDED ASSUMPTIONS.
- A1: HydraDB per-question retrieval stays under 1 s with concurrent equality queries. Checked in P1; fallback is to cap entities per seed.
- A2: DSGE with Evidence mentions still beats dense on tune. Checked in P2; if false, the result is published as negative and the product leads with path and sources.
- A3: A HydraDB volume tarball restores on the VM with the same image. Checked in P6; fallback is replay restore.
- A4: Release assets (cache subsets, volume) fit GitHub's 2 GB per-asset limit. Checked in P7.
Blocking for P6 only: the demo host decision.

## 13. Phase-1 record

Phase-1 S0 HydraDB findings (local Docker Desktop, 0.5.0) remain valid: `user: "0:0"` on a fresh volume, bearer token file, live tests pass, small snapshot import works, pilot retrieval p50 257 ms SQLite vs 457 ms HydraDB. The phase-1 component diagram with arms 1 to 8 is superseded by section 4.
