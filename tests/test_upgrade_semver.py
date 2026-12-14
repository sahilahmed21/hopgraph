import pytest

from proveit.upgrade.semver import parse, satisfies


@pytest.mark.parametrize("v,r,want", [
    ("10.1.0", "^9.0.0", False), ("9.39.5", "^9.0.0", True), ("10.0.0", "^9 || ^10", True), ("10.17.0", ">=8 <10", False),
    ("10.17.0", "^8.0.0 || ^9.0.0", False), ("3.1.4", "~3.1.0", True), ("3.2.0", "~3.1.0", False), ("0.2.5", "^0.2.0", True),
    ("0.3.0", "^0.2.0", False), ("22.24.0", "^20.19.0 || ^22.13.0 || >=24", True), ("21.0.0", "^20.19.0 || ^22.13.0 || >=24", False),
    ("18.2.0", ">=16", True), ("1.2.3", "1.x", True), ("2.0.0", "1.x", False), ("1.5.0", "1.2 - 1.9", True), ("2.0.0", "*", True),
    ("10.0.0", "^7.0.0 || ^8.0.0 || ^9.0.0", False), ("9.0.0", ">=7.0.0 <10.0.0", True), ("10.0.0", "<=9", False),
])
def test_satisfies(v, r, want):
    assert satisfies(v, r) is want


def test_unparseable_raises_instead_of_guessing():
    with pytest.raises(ValueError):
        satisfies("1.0.0", "github:foo/bar")
    with pytest.raises(ValueError):
        parse("latest")
