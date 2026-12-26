from gatekube.search.retrieve import rrf
from gatekube.types import Hit
from tests.helpers import sec

A, B, C = (sec("v1.38", anchor=x, text=x) for x in "abc")


def h(s, score=1.0, src="keyword"):
    return Hit(s, score, src)


def test_shared_item_wins():
    out = rrf([[h(A), h(B)], [h(B), h(C)]], k=60)
    assert [x.section.anchor for x in out] == ["b", "a", "c"]
    assert all(x.source == "hybrid" for x in out)


def test_no_duplicates():
    out = rrf([[h(A), h(B)], [h(A), h(B)]])
    assert len(out) == 2


def test_ties_stable_by_first_list():
    out = rrf([[h(A)], [h(C)]])
    assert [x.section.anchor for x in out] == ["a", "c"]


def test_empty():
    assert rrf([[], []]) == []
