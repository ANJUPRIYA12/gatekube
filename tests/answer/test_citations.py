from gatekube.answer.citations import deterministic_check, is_insufficient, split_statements
from tests.helpers import sec


def test_split_simple():
    st = split_statements("In Kubernetes v1.37, use `kubectl scale` [1]. It sets replicas [1][2].")
    assert [s.cites for s in st] == [[1], [1, 2]]
    assert st[0].text.startswith("In Kubernetes v1.37")


def test_split_marker_after_period_and_comma_list():
    st = split_statements("First fact. [3] Second fact [1, 2].")
    assert [s.cites for s in st] == [[3], [1, 2]]


def test_abbreviations_do_not_split():
    st = split_statements("Use a controller, e.g. a Deployment, for this [1].")
    assert len(st) == 1 and st[0].cites == [1]


def test_uncited_sentence_detected():
    st = split_statements("Pods are small [1]. They are great.")
    assert [s.cites for s in st] == [[1], []]


def test_newlines_and_bullets():
    st = split_statements("In Kubernetes v1.38, two steps:\n- create it [1]\n- apply it [2]")
    assert [s.cites for s in st] == [[], [1], [2]] or [s.cites for s in st] == [[1], [2]]


def test_lead_in_colon_line_merges_with_next():
    st = split_statements("In Kubernetes v1.38, two steps:\n- create it [1]\n- apply it [2]")
    assert all(s.cites for s in st)


def test_insufficient():
    assert is_insufficient("INSUFFICIENT")
    assert is_insufficient("  insufficient.\n")
    assert is_insufficient("**INSUFFICIENT**")
    assert not is_insufficient("The docs say X is insufficient for Y [1].")


def test_deterministic_ok():
    secs = [sec("v1.37", anchor="a"), sec("v1.37", anchor="b")]
    st = split_statements("A [1]. B [2].")
    assert deterministic_check(st, secs, "v1.37") == []


def test_deterministic_problems():
    secs = [sec("v1.37", anchor="a"), sec("v1.36", anchor="b")]
    st = split_statements("A [1]. B [2]. C [7]. D.")
    probs = deterministic_check(st, secs, "v1.37")
    kinds = sorted(p["kind"] for p in probs)
    assert kinds == ["missing_citation", "unknown_citation", "wrong_version"]


def test_deterministic_empty_answer():
    assert deterministic_check([], [sec("v1.37")], "v1.37")[0]["kind"] == "empty_answer"
