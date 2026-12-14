# Audit: cross-project version statements in the VersionQA-Software corpus

`scripts/audit_relations.py`, from `data_vqs/corpus.jsonl`. A hit is a row of project A that names project B and a dotted number within 30 characters. It is an upper bound on relation statements: many hits are links or examples.

| Source project | Names project | Hits | Source versions with a hit |
|---|---|---|---|
| pytorch | python | 323 | 7 |
| docker_compose | docker_engine | 128 | 85 |
| pandas | python | 121 | 41 |
| scipy | python | 109 | 35 |
| docker_engine | golang | 97 | 45 |
| scipy | numpy | 82 | 27 |
| docker_compose | golang | 78 | 57 |
| docker_engine | docker_compose | 78 | 37 |
| pandas | numpy | 65 | 23 |
| numpy | python | 33 | 17 |
| pandas | scipy | 18 | 14 |
| postgresql | python | 14 | 8 |

Examples (first hit per pair):

- pytorch -> python: `docs.python.org/3/library/functions.html#int "(in Python v3.11)")) – Number of channels in the input image`
- docker_compose -> docker_engine: `# Docker Compose release 2.12.2  Source: https://docs.dock`
- pandas -> python: `s/issues/4365)) * `read_html` tests now work with Python 2.6 ([GH 4351](https://github.com/pandas-dev/pand`
- scipy -> python: `r `DeprecationWarning` s).  This release requires Python 2.7 or >=3.4 and NumPy 1.8.2 or greater.  This is`
- docker_engine -> golang: `.com/docker/buildx/releases/tag/v0.7.1). * Update Golang runtime to Go 1.16.12.`
- scipy -> numpy: `).  This release requires Python 2.7 or >=3.4 and NumPy 1.8.2 or greater.  This is also the last release `

## Decision: no sealed relations test was built

A sealed test needs gold independent of the extractor (PyPI `requires_python` would serve) and enough questions for an interval. The corpus cannot supply them. Versions whose release notes state Python support, by a broad regex: scipy 21 of 53, numpy 2 of 21, pandas 6 of 90. That leaves about 30 answerable questions, too few for a confidence interval. Questions on the versions that state nothing are unanswerable from the corpus for every arm. A fresh extraction by a model would widen the set but make the gold depend on the extractor again. Not run.
