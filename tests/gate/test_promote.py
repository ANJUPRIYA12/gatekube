import copy
import json
from pathlib import Path

import pytest

from gatekube.gate import PromotionError, promote

FIX = Path(__file__).parent / "fixtures"


def res():
    r = json.loads((FIX / "answer_baseline_groq.json").read_text())
    r["notes"] = "real run"
    return r


def test_promote_writes_live_kind_file(tmp_path):
    out = promote(res(), branch="main", head_sha="bbbbbbb", dest_dir=tmp_path, now="t")
    assert out == tmp_path / "live-answer.json"
    data = json.loads(out.read_text())
    assert data["metrics"] == res()["metrics"]
    assert data["promoted"] == {"at": "t", "from_branch": "main"}


@pytest.mark.parametrize(
    "change,match",
    [
        ({"llm": "fake"}, "fake"),
        ({"llm": "recorded"}, "recorded"),
        ({"kind": "bench"}, "kind"),
        ({"notes": "HAND-MADE TEST FIXTURE"}, "fixture"),
        ({"git_sha": "other"}, "commit"),
    ],
)
def test_promote_refuses_non_real_or_foreign_results(tmp_path, change, match):
    r = res()
    r.update(change)
    with pytest.raises(PromotionError, match=match):
        promote(r, branch="main", head_sha="bbbbbbb", dest_dir=tmp_path, now="t")


def test_promote_only_from_main(tmp_path):
    with pytest.raises(PromotionError, match="main"):
        promote(res(), branch="feature/x", head_sha="bbbbbbb", dest_dir=tmp_path, now="t")


def test_retrieval_needs_llm_none(tmp_path):
    r = json.loads((FIX / "retrieval_baseline.json").read_text())
    r["notes"] = "real"
    r["git_sha"] = "s"
    assert promote(copy.deepcopy(r), "main", "s", tmp_path, "t").name == "live-retrieval.json"
    r["llm"] = "fake"
    with pytest.raises(PromotionError):
        promote(r, "main", "s", tmp_path, "t")


def test_head_sha_prefix_match(tmp_path):
    r = res()
    r["git_sha"] = "bbbbbbb"
    promote(r, "main", "bbbbbbb1234567890", tmp_path, "t")
