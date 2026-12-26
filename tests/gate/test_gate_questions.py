import pytest
import yaml

from gatekube.gate import load_questions, select_gate_questions


def qs():
    out = []
    n = 1
    for kind, count in (("ordinary", 14), ("version_diff", 6), ("unanswerable", 6)):
        for i in range(count):
            split = "holdout" if i == 0 else "dev"  # first of each kind is holdout
            out.append({"id": f"q{n:03d}", "kind": kind, "split": split})
            n += 1
    return out


CFG = {
    "answer_gate": {
        "question_ids": [],
        "select": {"ordinary": 12, "version_diff": 4, "unanswerable": 4},
    }
}


def test_selection_is_20_dev_questions_with_kind_mix():
    ids = select_gate_questions(qs(), CFG)
    by = {q["id"]: q for q in qs()}
    assert len(ids) == 20 == len(set(ids))
    assert all(by[i]["split"] == "dev" for i in ids)
    kinds = [by[i]["kind"] for i in ids]
    assert kinds.count("ordinary") == 12 and kinds.count("version_diff") == 4
    assert kinds.count("unanswerable") == 4


def test_selection_is_deterministic():
    q = qs()
    assert select_gate_questions(q, CFG) == select_gate_questions(list(reversed(q)), CFG)


def test_too_few_questions_is_an_error():
    with pytest.raises(ValueError, match="unanswerable"):
        select_gate_questions([q for q in qs() if q["kind"] != "unanswerable"], CFG)


def test_frozen_list_is_used_and_holdout_refused():
    cfg = {"answer_gate": {"question_ids": ["q002", "q003"], "select": {}}}
    assert select_gate_questions(qs(), cfg) == ["q002", "q003"]
    cfg["answer_gate"]["question_ids"] = ["q001"]  # holdout
    with pytest.raises(ValueError, match="holdout"):
        select_gate_questions(qs(), cfg)
    cfg["answer_gate"]["question_ids"] = ["q999"]
    with pytest.raises(ValueError, match="q999"):
        select_gate_questions(qs(), cfg)


def test_load_questions_merges_files_sorted(tmp_path):
    (tmp_path / "b.yaml").write_text(yaml.safe_dump([{"id": "q002"}]))
    (tmp_path / "a.yaml").write_text(yaml.safe_dump([{"id": "q003"}, {"id": "q001"}]))
    assert [q["id"] for q in load_questions(tmp_path)] == ["q001", "q002", "q003"]
