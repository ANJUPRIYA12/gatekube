"""Full 80-question run spread over days, and the shared daily Groq test budget."""

import pytest

from gatekube.fullrun import (
    calls_used,
    charge,
    code_fingerprint,
    is_complete,
    merge_slices,
    new_state,
    next_slice,
    record_slice,
    remaining_calls,
)

IDS = [f"q{i:03d}" for i in range(1, 81)]


def slice_result(ids, llm="groq", **metrics):
    base = {
        "answer_correct_rate": 0.8,
        "citation_valid_rate": 1.0,
        "wrong_version_rate": 0.0,
        "refusal_correct_rate": 1.0,
        "false_refusal_rate": 0.0,
        "p50_latency_ms": 1000,
        "p95_latency_ms": 2000,
        "tokens_per_question": 3000,
    }
    base.update(metrics)
    return {
        "kind": "answer",
        "measured_at": "2026-12-27T03:00:00Z",
        "git_sha": "abc",
        "llm": llm,
        "corpus": {"v1.38": "c"},
        "question_ids": list(ids),
        "metrics": base,
        "usage": {"calls_by_model": {"w": 2 * len(ids), "c": len(ids)}},
        "notes": "fixture",
    }


# --- slicing -----------------------------------------------------------------------------


def test_eighty_questions_take_three_days_at_thirty_a_day():
    st = new_state(IDS, git_sha="abc", code_fp="fp", now="2026-12-27T00:00:00Z")
    days = 0
    while not is_complete(st):
        ids = next_slice(st, max_questions=30)
        assert 0 < len(ids) <= 30
        record_slice(st, ids, f"slice-{days}.json", slice_result(ids))
        days += 1
    assert days == 3
    done = [i for s in st["slices"] for i in s["ids"]]
    assert sorted(done) == IDS and len(done) == len(set(done))


def test_next_slice_zero_budget_gives_nothing():
    st = new_state(IDS, git_sha="abc", code_fp="fp", now="t")
    assert next_slice(st, max_questions=0) == []


def test_record_rejects_mismatched_ids_and_mixed_llm():
    st = new_state(IDS, git_sha="abc", code_fp="fp", now="t")
    ids = next_slice(st, 10)
    with pytest.raises(ValueError, match="question"):
        record_slice(st, ids, "a.json", slice_result(ids[:5]))
    record_slice(st, ids, "a.json", slice_result(ids))
    ids2 = next_slice(st, 10)
    with pytest.raises(ValueError, match="llm"):
        record_slice(st, ids2, "b.json", slice_result(ids2, llm="fake"))


def test_code_fingerprint_changes_with_content(tmp_path):
    (tmp_path / "p").mkdir()
    f = tmp_path / "p" / "writer.md"
    f.write_text("a")
    fp1 = code_fingerprint([tmp_path / "p"])
    assert fp1 == code_fingerprint([tmp_path / "p"])
    f.write_text("b")
    assert code_fingerprint([tmp_path / "p"]) != fp1


# --- merging -----------------------------------------------------------------------------


def test_merge_weights_rates_by_questions_and_bounds_percentiles():
    a, b = IDS[:60], IDS[60:]
    ra = slice_result(a, answer_correct_rate=1.0, p95_latency_ms=2000, tokens_per_question=3000)
    rb = slice_result(b, answer_correct_rate=0.6, p95_latency_ms=5000, tokens_per_question=2000)
    m = merge_slices([ra, rb], git_sha="abc", now="2026-12-29T00:00:00Z")
    assert m["kind"] == "answer" and m["llm"] == "groq"
    assert sorted(m["question_ids"]) == IDS
    assert m["metrics"]["answer_correct_rate"] == pytest.approx(0.9)  # (60*1 + 20*.6)/80
    assert m["metrics"]["tokens_per_question"] == pytest.approx(2750)
    assert m["metrics"]["p95_latency_ms"] == 5000  # max: an upper bound, said in notes
    assert "upper bound" in m["notes"]
    assert m["merge"]["slices"] == 2


def test_merge_uses_denominators_when_given():
    a, b = IDS[:40], IDS[40:]
    ra = slice_result(a, refusal_correct_rate=1.0)
    rb = slice_result(b, refusal_correct_rate=0.0)
    ra["metrics"]["denominators"] = {"refusal_correct_rate": 3}
    rb["metrics"]["denominators"] = {"refusal_correct_rate": 1}
    m = merge_slices([ra, rb], git_sha="abc", now="t")
    assert m["metrics"]["refusal_correct_rate"] == pytest.approx(0.75)


def test_merge_keeps_fake_label():
    m = merge_slices([slice_result(IDS[:10], llm="fake")], git_sha="abc", now="t")
    assert m["llm"] == "fake"


def test_merge_refuses_mixed_llm():
    with pytest.raises(ValueError, match="llm"):
        merge_slices(
            [slice_result(IDS[:10]), slice_result(IDS[10:20], llm="fake")], git_sha="a", now="t"
        )


# --- daily Groq test budget ledger -------------------------------------------------------


def test_remaining_calls_resets_each_day():
    ledger = {"date": "2026-12-27", "calls": 40}
    assert remaining_calls(ledger, "2026-12-27", cap=60) == 20
    assert remaining_calls(ledger, "2026-12-28", cap=60) == 60
    assert remaining_calls(None, "2026-12-28", cap=60) == 60
    assert remaining_calls({"date": "2026-12-27", "calls": 75}, "2026-12-27", cap=60) == 0


def test_charge_accumulates_same_day_and_resets_next_day():
    led = charge(None, "2026-12-27", 10)
    led = charge(led, "2026-12-27", 15)
    assert led == {"date": "2026-12-27", "calls": 25}
    assert charge(led, "2026-12-28", 5) == {"date": "2026-12-28", "calls": 5}


def test_calls_used_prefers_per_model_counts_then_total_then_worst_case():
    r = slice_result(IDS[:10])
    assert calls_used(r, n_questions=10, worst_per_question=2) == 20  # max over models
    r["usage"] = {"calls": 25}
    assert calls_used(r, n_questions=10, worst_per_question=2) == 25
    r.pop("usage")
    assert calls_used(r, n_questions=10, worst_per_question=2) == 20
    r["llm"] = "fake"
    assert calls_used(r, n_questions=10, worst_per_question=2) == 0  # fake costs nothing
