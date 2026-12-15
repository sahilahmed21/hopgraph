# Judging path: 60 seconds

HopGraph reads a dependency-upgrade pull request and says what it will break before CI runs. Every number below is replayable.

## 1. Click (30 seconds)

1. Open <https://hopgraph.onrender.com>. If the free host is asleep, wait up to 30 seconds.
2. Under "Check another dependency PR", paste `https://github.com/ral-facilities/datagateway/pull/1866` and press **Check**.
3. Expect (about 18 seconds): finding R1, `@eslint/js` is imported, undeclared and no longer resolved, with the path and a pull request comment you can copy. CI on that pull request failed with a missing module. The pull request is in the sealed test split, so it was never used for tuning.
4. Scroll to the case graph, press **Before** and **After**, and watch `@eslint/js` go from resolved to gone.

## 2. Read three numbers (20 seconds)

Sealed ESLint-10 test, 187 pull requests, gold labels taken from what CI did (not written by us):

| Method | Failures caught | Green PRs wrongly flagged |
|---|---|---|
| HopGraph rules (no model call) | 63.3% | 41.6% |
| Flag every major bump | 100% | 100% |
| Retrieval plus a model (keyword, embeddings) | 74.5%, 88.8% | 68.5%, 83.1% |

A model given the same registry facts as the detector scores the same as the detector. We do not claim otherwise.

## 3. Replay (10 seconds)

```
make verify-upgrade
```

No model key, no spend, about 6 seconds. It checks the committed predictions against the recorded bundle. Without `make`: `PYTHONPATH=. python -m bench.upgrade.bundle verify eslint bench/upgrade/data/eslint10-v3`.

## Where it loses or ties

- A model given our extracted registry facts ties the rules. The value is the structured extraction, a cited path per finding and a check that costs no model call.
- The rules miss plugin crashes, config failures and lockfile failures (0 of 33 on the sealed test). A frozen TypeScript 6 transfer caught 1 of 10 failures.
- A second round on 70 pull requests from repositories nobody had collected: 20.0% of greens flagged, 72.0% precision, 51.4% recall. One package, small sample.
- On VersionQA-Software (documentation questions) a plain metadata filter with the same change records ties the graph at 0.826. On MultiHop-RAG the graph loses to dense retrieval.

Full numbers and protocol: [`bench/upgrade/RESULTS.md`](bench/upgrade/RESULTS.md), [`bench/upgrade/protocol.json`](bench/upgrade/protocol.json). No customers yet: see [`docs/GTM.md`](docs/GTM.md).
