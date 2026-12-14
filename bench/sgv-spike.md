# SelfGraph versioning spike (Node.js docs, 5 families x up to 10 versions)

Run: `PYTHONPATH=. python scripts/sg_versions.py nodejs sgv2 10` against a fresh HydraDB 0.5.0 volume, with no model provider keys set.
Raw rows: `bench/sgv-spike.json`.

What it does: each document version is stored with `insert.text(text, source_id=..., facts=..., replace_source=True)`, in version order. The facts come from code (one Section per heading, one Content per section-body hash), so no model call is made. `event_time` is a synthetic ordinal date, 30 days apart, because the corpus has no release dates.

Result: 44 inserts, 110 s end to end. For the 39 inserts that have a previous version, SelfGraph's `source_diff` (added and retired relation counts) matched the count predicted from a direct section comparison in all 39. `diff("2000-01-01")` returned 1,790 relations added and 1,309 retired for the namespace.

What this shows and does not show: it shows that `replace_source` retires exactly what a later version stops stating and keeps the rest, on HydraDB, at about 2.5 s per insert here. It is a consistency check, not an accuracy result: the facts and the expected counts come from the same section split, so it cannot show the section split itself is right. Only Node.js (5 of 17 projects' docs families) was run.
