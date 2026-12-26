import pytest

from gatekube.eval.retrieval import hit_at_k, mrr_at_k, summarize
from tests.helpers import sec

E = [("concepts/p.md", "x")]


def ranked(*anchors):
    return [sec("v1.38", anchor=a) for a in anchors]


def test_hit_at_rank_5_true_rank_6_false():
    assert hit_at_k(ranked("a", "b", "c", "d", "x"), E, 5)
    assert not hit_at_k(ranked("a", "b", "c", "d", "e", "x"), E, 5)


def test_mrr():
    assert mrr_at_k(ranked("a", "b", "x"), E, 5) == pytest.approx(1 / 3)
    assert mrr_at_k(ranked("a"), E, 5) == 0.0


def test_any_expected_counts():
    exp = [("concepts/p.md", "zz"), ("concepts/p.md", "b")]
    assert hit_at_k(ranked("a", "b"), exp, 5)
    assert mrr_at_k(ranked("a", "b"), exp, 5) == 0.5


def test_part_ignored():
    r = [sec("v1.38", anchor="x", part=2)]
    assert hit_at_k(r, E, 5)


def test_summarize_groups():
    rows = [
        {"version": "v1.38", "kind": "ordinary", "hit": True, "rr": 1.0},
        {"version": "v1.38", "kind": "version_diff", "hit": False, "rr": 0.0},
        {"version": "v1.37", "kind": "ordinary", "hit": True, "rr": 0.5},
    ]
    s = summarize(rows)
    assert s["n"] == 3
    assert s["hit_at_5"] == pytest.approx(2 / 3, abs=1e-4)
    assert s["mrr_at_5"] == pytest.approx(0.5)
    assert s["by_version"]["v1.38"]["hit_at_5"] == 0.5
    assert s["by_kind"]["version_diff"]["n"] == 1
