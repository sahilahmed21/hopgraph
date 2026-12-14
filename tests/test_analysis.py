from proveit.analysis import list_recall, scope_violation


def test_list_recall_counts_gold_items_in_the_top_k():
    ranked = ["x", "a", "y", "b", "z"]
    assert list_recall(ranked, {"a", "b", "c"}, 2) == 1 / 3
    assert list_recall(ranked, {"a", "b", "c"}, 5) == 2 / 3


def test_list_recall_of_empty_gold_is_none_not_a_perfect_score():
    assert list_recall(["a"], set(), 3) is None


def test_list_recall_with_room_for_the_whole_list_uses_gold_size():
    ranked = ["a", "x", "b", "c"]
    assert list_recall(ranked, {"a", "b", "c"}, 3) == 2 / 3


PV = {"p1": ("nodejs", "8.x"), "p2": ("nodejs", "6.x"), "p3": ("python", "3.12")}


def test_scope_violation_is_false_when_every_passage_is_in_scope():
    assert scope_violation(["p1"], {"nodejs"}, {"8.x"}, PV) is False


def test_scope_violation_flags_a_wrong_version_or_wrong_project():
    assert scope_violation(["p1", "p2"], {"nodejs"}, {"8.x"}, PV) is True
    assert scope_violation(["p1", "p3"], {"nodejs"}, {"8.x"}, PV) is True


def test_scope_violation_is_none_without_known_passages():
    assert scope_violation([], {"nodejs"}, {"8.x"}, PV) is None
    assert scope_violation(["unknown"], {"nodejs"}, {"8.x"}, PV) is None
