# Prove It: design, decisions and plan

Date: 2026-12-12. See [RESEARCH.md](RESEARCH.md) for evidence and [ARCHITECTURE.md](ARCHITECTURE.md) for the system. This document records why we chose what we chose, what would change our mind, the plan, cost and risk.

## 1. Thesis

The free SelfGraph tiers do not beat BM25 (measured). A win therefore has to come from three things we control: an LLM-built graph, a retrieval packer that follows graph distance, and an evaluation that is fair and rerunnable. If the graph still does not beat a strong hybrid baseline at equal budget, we pivot to what a vector index cannot do (superseded facts and path provenance) and say so honestly.

## 2. Decisions

| # | Decision | Why | Trade-off | Alternative rejected | Evidence |
|---|---|---|---|---|---|
| 1 | One public multi-hop benchmark, MuSiQue dev, fixed-seed sample | Built so single-hop shortcuts fail, so it rewards following bridges; fits the rule for a public benchmark | Legal or finance would have a clearer buyer story; MuSiQue test labels are hidden so we use dev with a held-out split | 2Wiki or HotpotQA as main; LegalBench-RAG (scores spans, not answers) | RESEARCH 7 |
| 2 | Tuning split (about 50) kept apart from the eval split | Avoid tuning on reported questions | Fewer eval questions | Tune on everything | Method |
| 3 | Equal packed token budget for all arms | The unfair first comparison (956 vs 420 tokens) would flip results | We own a packer | Each system's own context | RESEARCH 4 |
| 4 | Strong baseline: hybrid BM25 + dense with fusion, optional reranker | If we beat this, nobody can say we cheated | More work than naive RAG | Naive dense only | Judging FAQ |
| 5 | Plain-store control: dict walk over the same extracted facts | The judges' question "would it fall apart on a plain store"; DecisionGraph lost the tracks partly on this | Extra arm | Skip it | RESEARCH 6 |
| 6 | Graph arm = embedding seeds + distance-ranked packer | SelfGraph drops zero-BM25 passages, which are exactly the second-hop ones | Hypothesis, unproven | Use `retrieve` as is (ties BM25) | RESEARCH 2, 4 |
| 7 | Use native `algo.MSpaths` for two-entity questions | All three winners used it; shows HydraDB doing real work, not just storage; SelfGraph does not use it | Cannot filter retired versions; selects by string | Never use `algo.*` | RESEARCH 3, 6 |
| 8 | Switch off preference and decision extraction | Halves LLM calls; not needed for question answering | Loses preference and decision facts | Full 4-pass extraction | `llm_tasks`, measured 2 calls per paragraph |
| 9 | Concurrent `insert.text`, no custom extraction cache | Extraction runs before the write lock, so calls overlap | Need a concurrency limit and 429 handling | Our own two-phase pipeline | `insert.py:236` |
| 10 | Frozen artifact = `selfgraph export snapshot` JSONL | Portable, includes history, restores into an empty namespace | Restore time unmeasured | Ship the HydraDB store folder (portability unknown) | CLI help |
| 11 | EM/F1 as primary metric; LLM judge optional and from a different family | Judge independence needs a second provider; EM/F1 needs none | Less nuanced | Judge-only scoring | Env |
| 12 | Small corpus first (about 500 to 1,000 paragraphs), then scale | Insert time grew with graph size; write lease serializes; API rate limits | Smaller headline corpus | 2,000+ paragraphs from the start | RESEARCH 4, 5 |
| 13 | Linux VM from hour 0 | WSL broken and litellm blocked on this PC; the demo needs a server anyway | Setup time | Keep fighting Windows | RESEARCH 9 |
| 14 | Do not copy previous winners' code | Licenses unchecked; ideas only | None | Copy files | RESEARCH 6 |

Ideas we take from the winners: Baton's technique flags for cheap ablations; Waypoint's stampede-safe cache and its habit of logging failed experiments; DecisionGraph's strong plain-store control and abstain threshold. Weak spots we aim to beat: graph logic done in Python (hence arm 7 and 8 do traversal and path work inside SelfGraph and HydraDB), tiny self-built tests, untested Docker, committed large model files.

## 3. Why a win is plausible, and what would stop it

Plausible: judges care about a fair baseline, a graph doing real work, rerunnable numbers and go-to-market. Most entries will be weak on at least one. Our edge is rigor and a public benchmark.

What would stop it:
- The graph does not beat the strong baseline at equal budget (the main risk). Mitigation: the hour-4 gate and the pivot.
- LLM extraction is too slow or too expensive at scale. Mitigation: small corpus first; measure before scaling.
- HydraDB behaves differently from SQLite on insert speed or latency (untested). Mitigation: stage 0 measures it.
- Go-to-market ignored. Judging is half GTM; plan the pitch from the start.

## 4. Plan with gates

| Stage | Work | Acceptance |
|---|---|---|
| S0 (hours 0 to 2) | Linux VM or fixed WSL; Docker; HydraDB 0.5.0+ container; SelfGraph on `HydraDBStore`; insert speed at 100, 300, 500 paragraphs; 5 paragraphs through the chosen LLM; confirm 429 behaviour; ask organizers three questions (dev split, submission format, extra components) | Numbers recorded; HydraDB `/readyz` OK |
| S1 | Eval harness and arms 1 to 4 on the tuning split | Baseline EM/F1 and cost recorded |
| S2 (gate) | Arms 5 to 7 on the tuning split with LLM extraction and embeddings | Graph beats the hybrid baseline at equal budget by at least 5 points on all-gold recall, EM/F1 not worse, paired test. Otherwise pivot |
| S3 | Scale to the eval set; export and freeze the snapshot | Snapshot restores cleanly |
| S4 | Ablations; plain-store control; arm 8; load test | Results table with paired CIs and per-hop split |
| S5 | Demo, Loom, README, X post, article, one issue and PR for the code bounty | Submitted with spare time |

Time budget over 48 hours: first 4 setup and baseline; next 20 graph build and eval; next 16 analysis, demo; last 8 Loom, README, post, submit. Last round's deadline was extended 8 hours; do not rely on that.

## 5. Questions for the organizers (Discord)

1. Is dev split acceptable when the test labels are hidden?
2. What is the submission format this round (live link, repo, Loom, form)?
3. Are extra components (embedder, reranker, a hosted LLM) allowed next to HydraDB and SelfGraph?
4. Is code written before Dec 13 allowed, or must everything start at kickoff?
5. Does a PR merged before the event count for the $50 bounty?

## 6. Models and cost

Roles (owner has personal Azure deployments: luna, mini-5.4, an embedding model; a Gemini key that rate-limits):
- Extraction: mini-5.4 (cheap, high volume).
- Reader (same for every arm): mini-5.4 or luna, fixed at one.
- Judge (optional): Gemini, a different family.
- Embeddings: the Azure embedding deployment, one embedder for baseline and graph.

Measured: 2 LLM calls per paragraph, about 272 input tokens per call. Output tokens not measured; assumed about 200 per call.

Estimated usage (with a 2x allowance for re-extraction), not prices:
- Small (about 55 questions, 1,000 paragraphs): about 3.4M input, 0.9M output, 0.3M embedding tokens.
- Main (about 200 questions, 3,500 paragraphs): about 10M input, 3M output, 1M embedding tokens.

Cost = input millions x input price + output millions x output price + embedding millions x embedding price. Illustration only, at $0.25 per million input and $2 per million output, Main is about $8.50. Real Azure prices are not known to us.

Cost risks: hidden reasoning tokens on a reasoning model (set lowest effort and log real tokens), repeats (fix temperature 0 and cache), Azure tokens-per-minute limits (throttle). Guardrail: the client enforces a hard spend cap.

## 7. Contribution and article bounties

- Code bounty ($50): open a real issue from a bug found while building, wait for `/approved`, then PR with the AI Assistance section. Issues #1238, #1245, #1244 and #1232 already have fixes merged or open; #1207 and #1117 have no PR but are not labelled `approved-for-pr`, so ask first.
- Article bounty ($50): write up what was built, what failed and how it was fixed. Keep a running log of failed experiments from hour 0 (Waypoint's logs are the model).

## 8. Go-to-market (start now)

- Buyer for a multi-hop evidence tool: teams that must trust where an answer came from, such as contract review in legal. Anchor price to per-seat contract tools ($50 to $500 per seat per month; Legora about $3,000 per seat per year, competitor estimate).
- Produce: a one-page pitch (buyer, saving, price), a one-minute launch video, an X thread with one chart, a LinkedIn post, all tagging the HydraDB account.
- Do not cite market-size figures; sources conflict.

## 9. What we are not building

Multiple benchmarks, fine-tuned models, a custom graph engine, a polished UI before numbers exist, a self-improving loop (not asked this round).

## 10. Open items

- Azure credentials (endpoint, deployment names, API version, key) via a secure card; keys must not be pasted in chat or committed.
- Pick the Azure reader model (mini-5.4 or luna).
- Resolve WSL or provision a Linux VM.
- Decide the demo host.
- Check MuSiQue and winner repo licenses before reuse.
