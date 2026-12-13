# Does the role table give the right role?

Gold: 2Wiki `evidences` for the 500 eval questions. For each gold [person, relation, other], the graph edge between the two entities (either direction) gives `other` a role through `ROLES`; right means it equals the gold relation.

| gold relation | gold triples | linked by a family-typed edge | role is right | role is wrong |
|---|---|---|---|---|
| father | 141 | 93 (66%) | 92 (99% of linked) | 1 |
| mother | 37 | 29 (78%) | 29 (100% of linked) | 0 |
| spouse | 42 | 30 (71%) | 30 (100% of linked) | 0 |
| child | 6 | 2 (33%) | 2 (100% of linked) | 0 |
| sibling | 7 | 4 (57%) | 3 (75% of linked) | 1 |
