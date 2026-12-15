# Go-to-market: HopGraph upgrade review

Working launch brief for the upgrade-impact release. Customer adoption, pilot demand, and pricing remain unverified.

## 1. Product and buyer

**Product.** Paste a public npm dependency-upgrade PR to check for install and build risks. The reviewer gets a specific finding, the evidence path and a suggested check to copy into the PR. The worked ESLint replay stays available without the analyzer.

**First buyer hypothesis.** A platform lead responsible for shared lint, build, or runtime tooling across multiple workspaces. Reach them when a Renovate or Dependabot PR needs manual checking. The engineer reviewing the PR is the user.

**Worked upgrade.** The ESLint PR removed a transitive installation of `@eslint/js`. The repo's shared config still imports it. The recorded review aligns the exact catalog change with the import and shows a comment the reviewer can copy. The lint outcome comes from local workspace runs. [Upgrade PR](https://github.com/tgmarinho/t3-stack-turbo/pull/815/files) · [Run evidence](../bench/eslint-case/summary.json)

**What it complements.** Renovate and Dependabot open upgrade pull requests and link release notes; Context7 serves current library docs to coding agents. We have not benchmarked them. Our claim is narrower: a reviewer can see, per dependency, the matching lines between two exact versions with their sources, and an answer's passages are scoped to the version asked about.

## 2. Problem evidence (cited, not measured by us)

A 2026 measurement study of ten LLMs on 1,000 Stack Overflow tasks (Wang et al., [arXiv 2605.06279](https://arxiv.org/abs/2605.06279)) found 2,998 of 26,691 inline library uses (11.23%) naming a version that was never published, and 36.70% to 55.70% of tasks specifying at least one version with a known CVE. It is about versions models pick, not about documentation assistants. It motivates the problem; it is not evidence that HopGraph fixes it.

## 3. What a buyer pays today (public price, read 2026-12-14)

Mintlify lists Pro at $450 a month billed annually ($540 monthly) with 10,000 credits; an Assistant answer costs 25 credits and extra credits are $0.01 each, so one answer is $0.25 at the overage rate ([mintlify.com/pricing](https://mintlify.com/pricing)). Other vendors quote on request. Our measured reader cost is $0.00108 per question at assumed model prices: a cost to us, not a price. We have set no price.

## 4. What we measured, and what it does and does not show

| Result | Number | Limit |
|---|---|---|
| VersionQA-Software, version scope plus change records vs naive vector RAG | 0.826 vs 0.636, +0.190 [+0.112, +0.272], 706 rows, 508 groups | Model-written gold; same-family judge (93.3% agreement on a 120-answer re-mark); dev gate missed (+0.098) and waived in a dated amendment before the test split was read |
| Same, vs a plain metadata filter with the same change records | 0.826 vs 0.826, same passages on 706 of 706 | **The graph does not beat the filter.** The gain is version scope plus change records |
| Implicit "which version changed it" questions | 0.559 naive, 0.636 filter, 0.814 with change records | A post-hoc type slice |
| Version listing | 0.140 naive, 0.907 filter, 0.869 graph | A plain filter beats the graph here |
| **Upgrade review, sealed ESLint-10 test (187 PRs, gold = what CI did)** | False alarms on green PRs 41.6% vs 68.5% (keyword retrieval + model), 83.1% (embeddings + model), 100% (flag every major). Recall 63.3% | Ties a model given the same registry facts (62.5% precision vs 62.6%). Misses plugin, config and lockfile failures (0 of 33). Model reads from retrieval cost about $0.004 to $0.008 per PR; the detector makes no model call |
| Upgrade review, second round on 70 PRs from repos nobody had collected | False alarms 20.0%, precision 72.0%, recall 51.4% | One package, small sample; precision gap vs keyword retrieval has an interval that includes zero |
| Upgrade review, TypeScript 6 transfer (frozen detector) | Caught 1 of 10 failures, flagged 6 of 140 greens | Does not transfer for catching failures |
| 2WikiMultiHopQA (Wikipedia, not software) | all sources found 62.5% vs 48.4%, F1 +0.063; replicated on 500 fresh questions | Templated questions; MuSiQue no gain; MultiHop-RAG a loss |

Reports and the one-command replay are listed in `AGENTS.md`.

## 5. What is live, honestly

- **Dependency review** runs in the browser over stored data. Keyword matching on release notes: it can miss a change described without those words and can include a line that only mentions one. 17 projects only.
- **`/api/diff`** uses SelfGraph (`insert.text(replace_source=True)`, `source_diff`) on its embedded SQLite store. No model call.
- **`/api/ask`** is version-scoped retrieval over 9,205 passages of six projects; the version scope is read from HydraDB, loaded by SelfGraph at boot, and the passages are held in memory. It returns the scope, how many change records and document passages were read, and a lexical check that the version numbers and names in the answer appear in those passages.
- **Cost and uptime.** Free Render plan (sleeps when idle; a keep-awake workflow pings it), a per-boot spend cap, a per-client rate limit. The cap is not a provider-enforced limit.

## 6. What we have not done

No customer or design-partner conversation. No observed engineer using it. No price test. The submission form, launch video and X article are the owner's and are not verified here.

## 7. Pilot we would run

Bring one repo and up to three real dependency upgrades. Compare time to a usable comment, citation accuracy, and which proposed checks the team keeps. Track use on a second PR separately from pilot interest. [Public pilot issue draft](https://github.com/sahilahmed21/hopgraph/issues/new?title=Upgrade%20review%20pilot)

## 8. Launch sequence

1. Open directly on the homepage desk with the local lint failure selected. Go to the cited import, inspect the pinned source, and copy the comment. Send every launch surface to that same review.
2. On the scoreboard, start from the recall-against-false-alarms chart: retrieval and flag-every-major buy recall by flagging most green PRs; the rules flag fewer. Then show the reduction in false alarms against flagging every major bump. Show the model tie, one missed CI failure, and the TypeScript transfer result. Replay the frozen ESLint bundle.
3. Invite maintainers reviewing shared tooling to bring one public PR. For five first-time reviewers, track whether they can cite the correct source and copy a usable note within 90 seconds. Record return use and willingness to pay as distinct signals.

**Launch copy.** A routine ESLint bump broke lint. HopGraph traced it to an undeclared import in the repo's shared config. Follow the exact line, copy the review, and inspect the misses on held-out PRs. [Worked case](../bench/eslint-case/summary.json) · [Sealed results](../bench/upgrade/RESULTS.md)
