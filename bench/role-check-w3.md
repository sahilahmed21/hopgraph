# Does the role table give the right role?

Gold: 2Wiki `evidences` for the 500 eval questions. For each gold [person, relation, other], the graph edge between the two entities (either direction) gives `other` a role through `ROLES`; right means it equals the gold relation.

| gold relation | gold triples | linked by a family-typed edge | role is right | role is wrong |
|---|---|---|---|---|
| father | 137 | 90 (66%) | 90 (100% of linked) | 0 |
| mother | 41 | 31 (76%) | 31 (100% of linked) | 0 |
| spouse | 45 | 33 (73%) | 33 (100% of linked) | 0 |
| child | 6 | 5 (83%) | 5 (100% of linked) | 0 |
| sibling | 4 | 3 (75%) | 2 (67% of linked) | 1 |
