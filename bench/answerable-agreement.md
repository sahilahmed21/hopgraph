# SelfGraph `check_answerable` as the live refusal gate

The live Q&A refuses a question that names a version the corpus does not have. Until now that was a hand-written
token matcher (`unknown_versions`). Once the version graph is loaded into HydraDB, the refusal now asks SelfGraph:
`check_answerable(question, terms=["<project> <version>"])`; `not_answerable` for every named project means refuse. The
rules matcher stays as the fallback (graph not loaded yet, or `check_answerable` raised) and as the comparison.

Reproduce: `python scripts/answerable_agreement.py graph.sqlite` (loads `data_vqs` into a local SQLite SelfGraph, 1,073
sources, about 13 s, then runs 2,000 questions with no model call).

Questions are "What changed in <project> <version>?" for every registry label (real) and for variants of it.

| Case | n | raw `check_answerable` agrees with rules | gate (raw + our label matching) agrees with rules |
|---|---|---|---|
| registry label (real) | 637 | 637 | 637 |
| made-up major (fake) | 626 | 626 | 626 |
| made-up minor (fake) | 626 | 618 | 626 |
| series label + patch (`4.x` -> `4.7.3`, real) | 10 | 0 | 10 |
| prefix label + patch (`14.0` -> `14.0.0`, real) | 111 | 99 | 99 |

Findings:

- On real labels and made-up versions the two gates agree on every case, so the graph refuses what the rules refused.
- Raw `check_answerable` matches entity names exactly. It does not know that `4.x` covers `4.7.3`, so the gate keeps our
  label matching (`_covers`) to pick the label, and SelfGraph decides whether `<project> <label>` exists. Raw alone would
  wrongly refuse the 10 series cases.
- 12 cases differ in the other direction: the rules gate refuses `postgresql 14.0.0`, `pytorch 2.2.0`, `pandas 3.0.0`
  although the corpus has `14.0`, `2.2`, `3.0`. SelfGraph answers them, and it is right: those are the same releases.
  The rules `_covers` misses the case where the question token extends the label. We did not change the rules for it.
- Not measured: whether the refusal gate changes answer accuracy on the labelled questions (the gate only decides refuse
  or not, and refusals are the same on all but those 12 cases).
