# Go-to-market audit and plan

Audit date: 2026-12-13, updated 2026-12-14 (rows 1 and 5 refreshed), before the 2026-12-15 09:00 IST deadline. Every status below was checked in the repository on this date. Claims about market size, customers or willingness to pay are deliberately absent: we have no evidence for them, and section 5 says how to get some.

## 1. Submission requirements: status

The organizers asked for five things plus a form that has not been published yet.

| # | Requirement | Status | What is missing |
|---|---|---|---|
| 1 | Deployed site users can use | Done, with a caveat. https://sahilahmed21.github.io/hopgraph/ (GitHub Pages) calls the live server `https://collosal.tailc7e35b.ts.net:8443` (Tailscale Funnel to a home PC) and falls back to recorded results when it is offline. | The live server is one PC with one shared rate limit and a $2.50 spend cap; it went down once on 2026-12-14 when Docker crashed. Needs a watchdog and sleep disabled. The Docker/Caddy production files are still untested. |
| 2 | Repo folder with the benchmark harness | Built, untested on a clean machine. | `make eval` has never run on Linux. The cache and HydraDB volume are not published. Nothing is committed to git. |
| 3 | Technical walkthrough video, no AI voiceover, owner's face on screen | Not started. Only the owner can record it. | Script in section 7. |
| 4 | Launch video for social media | Not started. Only the owner can record it. | Script in section 8. |
| 5 | Open-sourced GitHub repo | Done. https://github.com/sahilahmed21/hopgraph is public, MIT licence, CI green on `replay` and `test`. | Secrets, caches and data are excluded. |
| 6 | Submission form | Not yet published by the organizers. | Watch Discord. |

Judging is equal weight between engineering and go-to-market. The submission is only complete when items 1 to 5 exist, so items 1, 2 and 5 are the critical path.

## 2. Claim audit: what the site and README say versus the data

Each claim was compared with `bench/report-w2-eval-1.md` and `bench/report-eval-final-1.md`.

| Claim | Verdict |
|---|---|
| 2Wiki F1 0.528 to 0.591, all-gold 0.484 to 0.625, p < 0.001 | Matches `bench/report-w2-eval-1-replay.md` (the exactly replayable rescoring; the live report said 0.600 before the single-flight fix). `tests/test_app.py` now fails if `proveit/web/results.json` drifts from the reports. |
| "Setting frozen before the 2Wiki run" | True. `bench/frozen.json` was selected on 50 MuSiQue tune questions and 2Wiki ran once. There is exactly one 2Wiki result and no tuning on it. |
| MuSiQue shows no significant gain | Stated on the site and in the README. Keep it. It is the strongest honesty signal we have. |
| Cost per question is the same as vector RAG | True at the assumed prices ($0.00055 both). The prices are our assumptions, not Azure rates. The site says so. |
| Retrieval adds about 150 ms | `bench/report-w2-latency-c1.md`: 162 ms median against 9.8 ms for dense, one query at a time. At concurrency 4 it was 190 ms (w2) and 618 ms (w3), so quote the single-query figure with that caveat. |
| Four-hop questions "stay hard" | True for all-gold (0.000 dense, 0.052 graph). Do not claim a four-hop gain. Four-hop F1 is high for every arm, and BM25 is highest (0.783 against 0.721 for the graph and 0.679 for dense). The no-retrieval arm scores 0.429 on these questions, which suggests many four-hop answers are guessable (for example comparisons with two possible answers). This is our reading and has not been tested. |
| "The gain comes from the entity links, not the database" | Supported by the plain-dict control (F1 0.591 for both, identical answers). It is also the biggest threat to the pitch: a judge can ask what HydraDB adds. The honest answer is the stored path and sources, a query interface over the graph, and persistence. Say this directly rather than hoping nobody asks. |

Problems found while auditing, with the fix:

1. **The README referenced a missing `LICENSE`.** Fixed: `LICENSE` added (MIT, copyright line uses the GitHub handle).
2. **Rate limit would be global behind a proxy.** `RateLimit` keys on `request.client.host`. Behind Caddy that is the proxy's address, so all visitors would share 10 questions per minute. Fixed in code: `serve --behind-proxy` trusts `X-Forwarded-For`, and the production compose file starts the API with it and exposes only Caddy's ports. Untested until deployed.
3. **Demo cost shows `$0` for cached questions.** The page now says "served from cache". The example questions are real outcomes from the frozen 2Wiki run: the first four question ids (sorted, no hand-picking) where the graph was right and vector wrong (54 in total), and the first four where vector was right and graph wrong (21 in total). They are cached and free. Users typing their own question trigger live calls, which is where the spend cap matters.
4. **The Docker link between the API and HydraDB is untested.**
5. **MuSiQue's licence is unconfirmed.** Secondary sources say CC BY 4.0. The README states it is unconfirmed. Do not redistribute the benchmark text in the repo.
6. **Docker is not responding on the build machine** at the time of this audit (engine returns HTTP 500). HydraDB cannot be started until that is fixed.

## 3. Who needs this

The finding that matters for positioning: the graph helps when the second document you need shares no words with the question. In our data that is the two-hop case (all-gold 0.600 to 0.762 on 400 questions), and it does not help on four-hop questions.

Three audiences fit that, in order of how directly our evidence supports them. None of them has been interviewed.

1. **Analysts who join facts across reports.** The demo questions are exactly this shape: "where was the father of X born". Evidence: the 2Wiki result.
2. **Teams that must show their sources.** Every answer lists the passages used and the link that added each one. Evidence: the demo output. We have not shown that reviewers value this.
3. **Teams already running vector RAG.** Same reader, same cost per question, one added retrieval step. Evidence: the measured cost table.

Where we are weak: other teams are choosing domain benchmarks (legal MAUD, temporal finance ECT-QA, FinMultiHopQA) with an obvious buyer. Our benchmarks are general Wikipedia multi-hop sets. The honest framing is "the retrieval method is general; here is the measured proof on two public sets", not "a legal product".

## 4. Unit economics (measured, at assumed prices)

| Item | Value | Source |
|---|---|---|
| Reader cost per question | $0.00055 for every arm | `bench/report-w2-eval-1.md` |
| Graph build | $4.48 for 3,317 paragraphs, about $1.35 per 1,000 | ingest log, 2Wiki |
| Extra retrieval time | about 150 ms on HydraDB, about 3 ms on plain dicts | p50, concurrency 1 |
| Extracted graph size | 37,185 entities and 25,330 relations for 3,317 paragraphs | ingest log |

The graph build is a one-time cost per corpus and is the only extra cost compared with vector RAG. Incremental updates to a corpus have not been measured here, so do not claim them.

## 5. Would they pay: what we can and cannot say

We cannot say. There is no customer conversation, pilot or price test behind any number in this repository. The pricing shapes that follow are hypotheses to test, not findings.

- Hypothesis A: a per-corpus build fee plus a per-query fee that tracks reader cost.
- Hypothesis B: open-source library free, hosted graph store and support paid.

A cheap test inside the hackathon window: post the demo link with three example questions on X and in the hackathon Discord and ask one concrete question, "what documents would you point this at?". Even five replies from people with real corpora are better evidence than any estimate. Record the answers in this document with the date.

## 6. Competition and positioning

What I verified: the previous-winner READMEs for Baton, Waypoint and DecisionGraph, read earlier in this project. I did not verify claims about other winners (Rewire, PageFault) or event dates found in a pasted analysis, so none are used here.

Positioning that follows from our own evidence:

- Lead with the measured result and the method (rerun every number, frozen setting, run once, control arm). This is the engineering half of the judging and the part other teams are least likely to match.
- Show the losing benchmark openly. A single clear loss is the evidence that the winning number was not tuned, which matters because the organizers disqualify overtuning.
- Show the plain-dict control as part of the story: "the gain comes from the extracted links; HydraDB stores and serves them with a path". Do not hide it.

## 7. Technical walkthrough video (about 5 minutes, owner's face and voice)

1. **Problem (30 s).** Vector search finds look-alikes, not the next document in a chain. Show one 2Wiki question where vector RAG answers wrongly and the graph answers correctly, with the chain on screen.
2. **Method (60 s).** Diagram from the site: seeds, entities from HydraDB, expansion, 1,000-token packing, same reader.
3. **Fairness (60 s).** Same text, same reader, same budget; dense baseline plus BM25 and hybrid; the setting frozen on MuSiQue; one run on 2Wiki.
4. **Results (60 s).** 2Wiki table with confidence intervals; then MuSiQue, stated plainly as no significant gain; then the plain-dict control and what HydraDB adds.
5. **Rerun (45 s).** Show `make eval-2wiki` finishing from cache and matching the table.
6. **Limits and next (30 s).** Four-hop questions, one reader, content-filter exclusions, no customer data yet.

## 8. Launch video (about 45 seconds, for social)

Open on the live demo: type a two-hop question, show vector RAG failing and the graph answering with its chain. One sentence on the result ("found every needed paragraph for 62.5% of questions against 48.4%"). One sentence on how to check it ("every number reruns from the repo"). End on the link. No claims beyond what section 2 supports.

## 9. X article outline (best-article prize)

1. A real failing question and its evidence chain.
2. Why look-alike search misses the second document.
3. The method in one diagram.
4. The result on two benchmarks, including the one we lost, and why that makes the other result more believable.
5. What the control taught us: the links matter more than the database.
6. How to rerun it.

## 10. Remaining plan

| Order | Task | Owner | Note |
|---|---|---|---|
| 1 | Choose host and deploy | Owner decides, assistant builds | Recommended: a small VPS. A laptop tunnel dies when the laptop sleeps. |
| 2 | Fix Docker, restart HydraDB | Assistant, with owner's go-ahead | Required for the HydraDB-backed demo. |
| 3 | Add `LICENSE`, commit, publish repo and release assets | Assistant prepares, owner approves | Exclude `deploy/token.txt`, `deploy/.env`, `.env`, `cache/` and `results/` from git. |
| 4 | `make eval` on a clean Linux machine | Assistant | Biggest unverified claim in the README. |
| 5 | Concurrency-1 latency pass | Assistant | Needed before quoting a latency figure. |
| 6 | Post demo, collect replies | Owner | Section 5. |
| 7 | SelfGraph issue and pull request | Owner approves each public action | The $50 prize needs work done inside the hackathon window. |
| 8 | Record both videos, publish article, submit form | Owner | Only the owner can do these. |
