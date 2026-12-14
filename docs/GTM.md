# Go-to-market: HopGraph upgrade review

Updated 2026-12-15, before the 09:00 IST deadline. Every status below was checked against the repository or the live site on this date. We have no customer, no pilot and no price test, and nothing here claims otherwise.

## 1. Product and buyer

**Product.** HopGraph helps a reviewer decide whether a dependency upgrade is safe to approve. Paste a `requirements.txt`, `package.json`, `Dockerfile` or `go.mod` and, for each dependency in the corpus, it lists the removal, deprecation and breaking-change lines stored for the releases between your version and the newest one covered, with the release-notes link. Anything outside the corpus or its version range is marked *not covered*. A second view compares any two versions of a project, and a third answers a version-specific question with the sources it used, refusing a version the corpus does not have.

**First buyer hypothesis.** A platform lead responsible for shared lint, build, or runtime tooling across multiple workspaces. Reach them when a Renovate or Dependabot PR needs manual checking. The engineer reviewing the PR is the user.

**Worked upgrade.** The ESLint example connects the upstream v10 config lookup change to separate Next.js and API configs in one real Renovate PR. Its recorded review previews and copies the same selected findings and source links. When HydraDB is available, the trace panel reads the editor-reviewed release-to-finding-to-citation path. [Upgrade PR](https://github.com/tgmarinho/t3-stack-turbo/pull/815/files)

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
