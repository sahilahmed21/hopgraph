# Upgrade-impact benchmark: results

Question: for a Renovate pull request that bumps a dependency to a new major version, can facts known before CI runs
(the repo's imports, lockfile, Node pin, install settings, and the registry's peer and engine ranges) predict whether CI goes red?
The gold label is the real CI outcome, read by separate code (`bench/upgrade/label.py`) that the detector never imports.

Everything here is recomputable. `make verify-upgrade` re-runs the rules, labeler and scorer offline from a 6.3 MB bundle
(no network, no spend) and checks that every prediction matches the committed file.

## Setup

- Population: all Renovate-authored "Update dependency eslint to v10" PRs found by search (created since 2026-01-01), one per repo. 585 repos collected.
- Split by repo hash: `sha256(repo)[0] < 77` is dev, the rest is test. Rules, labeler patterns and the CI-exercise regex were changed only after reading dev cases.
- Gold: red means a failed check at head, no failed check at base, and a readable failed-job log. Green means no failed check at head and at least one passing build/test/lint-style check. Everything else is excluded and counted.
  Test: 98 red, 90 green. Dev: 49 red, 38 green. Excluded across all 585: 122 no head checks, 74 base already red, 59 green without a build or test check, 35 no passing base check, 19 no log.
- Arms: `detector` (rules R1 undeclared import that left the resolved set, R2 Node engines, R3 peer range that excludes the new version, R6 stale lockfile under a frozen install),
  `flag_major` (every major bump breaks), `llm_notes` (an LLM reads ESLint's migration guide and a text summary of the repo),
  `llm_notes_reg` (the same plus the registry peer and engine table the graph gets). The LLM is `gpt-5.4-mini-assistant-dev`, one call per case, temperature unset.
- Protocol: `bench/upgrade/protocol.json` fixes the hypotheses and the code hashes before the test split was scored.

## Sealed test result (n=187 cases that every arm answered)

| Arm | Recall on red | False-positive rate on green | Precision | Abstained |
|---|---|---|---|---|
| detector | 0.633 | 0.416 | 0.626 | 18 |
| flag_major | 1.000 | 1.000 | 0.524 | 0 |
| llm_notes | 0.602 | 0.382 | 0.634 | 0 |
| llm_notes_reg | 0.612 | 0.404 | 0.625 | 0 |

Paired bootstrap, detector minus control, 95% interval:

- vs flag_major: false-positive rate -0.584 [-0.688, -0.481]; precision +0.102 [+0.037, +0.170]; recall -0.367 [-0.464, -0.277].
- vs llm_notes: precision -0.008 [-0.095, +0.083]; recall +0.031 [-0.097, +0.158]; false-positive rate +0.034 [-0.097, +0.163].
- vs llm_notes_reg: precision +0.001 [-0.089, +0.103]; recall +0.020 [-0.115, +0.154]; false-positive rate +0.011 [-0.141, +0.150].

Pre-registered decisions:

- H1, detector false-positive rate below flag_major: **supported**.
- H2, detector precision above flag_major: **supported** (the interval excludes 0).
- H3, detector better than an LLM given the same facts: **not supported**. The detector and both LLM arms are statistically indistinguishable on recall, false-positive rate and precision.

So the detector does not predict outcomes better than an LLM that has read the migration notes. Precision of 0.63 is also modest in absolute terms: about one flag in three is wrong.

## What the detector does differently: it names the right failure (exploratory, not pre-registered)

Among the gold-red test cases an arm flags, the share whose predicted failure class matches a class found in the CI log:

| Arm | Flagged red cases | Class matches | Share |
|---|---|---|---|
| detector | 62 | 46 | 0.742 |
| llm_notes | 59 | 12 | 0.203 |
| llm_notes_reg | 60 | 23 | 0.383 |

This cut was added after the test split was scored, so treat it as a lead, not a result. The LLM often flags correctly for the wrong reason.
Every detector finding also carries the graph path that fired it (for example file, IMPORTS, package, retired RESOLVES_TO), costs no model call, and is deterministic.

## Per failure class (test, detector recall)

| Class | Caught / red |
|---|---|
| PEER | 30 / 37 |
| ENGINE | 9 / 12 |
| MISSING_MODULE (undeclared import) | 7 / 9 |
| LOCKFILE | 0 / 11 |
| PLUGIN_API (a plugin crashes at runtime) | 0 / 14 |
| CONFIG | 0 / 8 |
| UNKNOWN | 0 / 6 |
| RULE_VIOLATION | 0 / 1 |

The detector models install and resolution failures. It cannot see a plugin that crashes on new APIs, a config format change or new lint-rule violations.
R6 (stale lockfile) worked on dev (1 of 8) and not on test (0 of 11). It is the weakest rule.

## Transfer to a second package: typescript 6 (frozen detector, no tuning)

`bench/upgrade/protocol-typescript6.json`. 260 repos collected, 150 with gold labels: 10 red, 140 green. Every case was scored once.

| Arm | Recall | False-positive rate | Precision |
|---|---|---|---|
| detector | 1 / 10 (0.10, interval [0.02, 0.40]) | 6 / 140 (0.043, interval [0.02, 0.09]) | 1 / 7 (0.143) |
| flag_major | 1.00 | 1.00 | 0.067 |

The detector raises few false alarms (false-positive rate 0.957 lower than flag_major, interval [-0.986, -0.919]) but it **does not transfer for catching failures**: PEER 0 of 3.
It abstained on 36 of 150 cases. With only 10 red cases the recall estimate is loose. No LLM arms were run on this pair.

## HydraDB backend

`proveit/upgrade/hydra_graph.py` writes each case graph into a HydraDB namespace through SelfGraph, reads it back, and `graph.parity` compares it with the dict control on every query the rules make.
Result: 21 cases (6 dev, 15 test) across two fresh containers, 3,375 entities and 8,174 relations, 0 mismatches, and identical verdicts.
A HydraDB container with 512 MiB holds about 1,000 entities comfortably and fails near 3,800, so only the verdict-preserving slice is loaded (150 to 200 entities per case).
One real finding: SelfGraph lowercases entity ids, so `src/App.vue` came back as `src/app.vue`. The original text is now stored in the entity name and read from there.
The live route uses the dict backend: HydraDB 0.5.0 cannot delete or rewrite a namespace, so per-request writes would grow without bound.

## Honest limits

- The majority of reds the detector misses are failures it does not model. Precision 0.63 is modest, and the tie with an LLM means the accuracy edge is zero.
- Peer dependents are found by name (a resolved package whose name contains the bumped package's name). That fits ESLint and TypeScript plugins and would miss dependents named otherwise.
- `bun.lock` is not read. Repos without a readable lockfile abstain.
- The green label depends on a check-name regex. A repo whose CI does not exercise the code is excluded, not counted as green.
- The TypeScript transfer is not in the offline bundle: its cases, labels and predictions are committed, but `make verify-upgrade` replays ESLint only.
- Small samples: 98 red and 90 green on test for ESLint, 10 red for TypeScript.
- LLM arms ran once per case with the deployment default sampling. Spend was metered at a deliberately high token price and totalled about $4.1 across dev and test, under the $5 cap.
- Amendments to the detector after the freeze are listed in `protocol.json`: an inert R2 (swapped fields in the pin row) fixed before any test prediction existed, URL quoting, and a refactor after scoring that changed no prediction (all 399 test predictions identical).
