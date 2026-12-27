"""Quality gate: compare a candidate result to the live baseline.

All numbers here come from hand-made fixtures in tests/gate/fixtures; none is a measurement.
"""

import copy
import json
from pathlib import Path

import pytest

from gatekube.gate import (
    BLOCK,
    INVALID,
    PASS,
    compare,
    exit_code,
    load_config,
    render,
)

FIX = Path(__file__).parent / "fixtures"
CONFIG = Path(__file__).parents[2] / "config" / "gate.yaml"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


@pytest.fixture
def cfg():
    return load_config(CONFIG)


@pytest.fixture
def ans_base():
    return load("answer_baseline_groq.json")


@pytest.fixture
def ret_base():
    return load("retrieval_baseline.json")


def row(report, metric):
    [r] = [r for r in report.rows if r.metric == metric]
    return r


# --- identical / improved results pass --------------------------------------------------


def test_identical_answer_result_passes(cfg, ans_base):
    rep = compare(copy.deepcopy(ans_base), ans_base, cfg)
    assert rep.status == PASS
    assert exit_code(rep) == 0
    assert all(r.verdict == "ok" for r in rep.rows)


def test_identical_retrieval_result_passes(cfg, ret_base):
    rep = compare(copy.deepcopy(ret_base), ret_base, cfg)
    assert rep.status == PASS
    # only the production mode is gated
    assert {r.metric for r in rep.rows} == {"hybrid_rerank.hit_at_5", "hybrid_rerank.mrr_at_5"}


def test_better_numbers_pass(cfg, ans_base):
    cand = copy.deepcopy(ans_base)
    cand["metrics"]["answer_correct_rate"] = 0.95
    cand["metrics"]["p95_latency_ms"] = 1000
    assert compare(cand, ans_base, cfg).status == PASS


# --- each kind of regression blocks -----------------------------------------------------


def test_deliberately_worse_prompt_is_blocked(cfg, ans_base):
    rep = compare(load("answer_worse_prompt_groq.json"), ans_base, cfg)
    assert rep.status == BLOCK
    assert exit_code(rep) == 1
    blocked = {r.metric for r in rep.rows if r.verdict == "WORSE"}
    assert {
        "answer_correct_rate",
        "citation_valid_rate",
        "wrong_version_rate",
        "refusal_correct_rate",
    } <= blocked
    # improvements in the same run do not hide the regressions
    assert row(rep, "tokens_per_question").verdict == "ok"


@pytest.mark.parametrize(
    "metric,value",
    [
        ("answer_correct_rate", 0.69),  # drop 0.11 > 0.10
        ("citation_valid_rate", 0.89),  # drop 0.06 > 0.05
        ("wrong_version_rate", 0.06),  # any rise
        ("refusal_correct_rate", 0.99),  # any drop
        ("false_refusal_rate", 0.13),  # rise 0.08 > 0.07
        ("p95_latency_ms", 3800),  # +800 > max(300, 750)
        ("tokens_per_question", 3600),  # +400 > 320
    ],
)
def test_single_regression_beyond_tolerance_blocks(cfg, ans_base, metric, value):
    cand = copy.deepcopy(ans_base)
    cand["metrics"][metric] = value
    rep = compare(cand, ans_base, cfg)
    assert rep.status == BLOCK
    assert row(rep, metric).verdict == "WORSE"


@pytest.mark.parametrize(
    "metric,value",
    [
        ("answer_correct_rate", 0.70),  # drop exactly 0.10: allowed
        ("citation_valid_rate", 0.90),
        ("false_refusal_rate", 0.12),
        ("p95_latency_ms", 3750),  # +750 == 25% of 3000
        ("tokens_per_question", 3520),  # +10%
    ],
)
def test_change_within_tolerance_passes(cfg, ans_base, metric, value):
    cand = copy.deepcopy(ans_base)
    cand["metrics"][metric] = value
    rep = compare(cand, ans_base, cfg)
    assert rep.status == PASS, render(rep)


def test_latency_absolute_floor_used_when_baseline_small(cfg, ans_base):
    base = copy.deepcopy(ans_base)
    base["metrics"]["p95_latency_ms"] = 400  # 25% = 100 ms, floor 300 ms wins
    cand = copy.deepcopy(base)
    cand["metrics"]["p95_latency_ms"] = 690
    assert compare(cand, base, cfg).status == PASS
    cand["metrics"]["p95_latency_ms"] = 710
    assert compare(cand, base, cfg).status == BLOCK


def test_retrieval_regression_in_production_mode_blocks(cfg, ret_base):
    cand = copy.deepcopy(ret_base)
    cand["metrics"]["hybrid_rerank"]["hit_at_5"] = 0.70
    rep = compare(cand, ret_base, cfg)
    assert rep.status == BLOCK
    assert row(rep, "hybrid_rerank.hit_at_5").verdict == "WORSE"


def test_retrieval_regression_in_other_mode_is_not_gated(cfg, ret_base):
    cand = copy.deepcopy(ret_base)
    cand["metrics"]["keyword"]["hit_at_5"] = 0.0
    assert compare(cand, ret_base, cfg).status == PASS


def test_missing_metric_in_candidate_blocks(cfg, ans_base):
    cand = copy.deepcopy(ans_base)
    del cand["metrics"]["p95_latency_ms"]
    rep = compare(cand, ans_base, cfg)
    assert rep.status == BLOCK
    assert row(rep, "p95_latency_ms").verdict == "MISSING"


def test_missing_production_mode_blocks(cfg, ret_base):
    cand = copy.deepcopy(ret_base)
    del cand["metrics"]["hybrid_rerank"]
    rep = compare(cand, ret_base, cfg)
    assert rep.status == BLOCK


def test_metric_missing_from_both_is_not_measured(cfg, ans_base):
    base = copy.deepcopy(ans_base)
    del base["metrics"]["tokens_per_question"]
    cand = copy.deepcopy(base)
    rep = compare(cand, base, cfg)
    assert rep.status == PASS
    assert row(rep, "tokens_per_question").verdict == "not measured"


def test_null_metric_counts_as_missing(cfg, ans_base):
    cand = copy.deepcopy(ans_base)
    cand["metrics"]["answer_correct_rate"] = None
    assert compare(cand, ans_base, cfg).status == BLOCK


def test_metric_only_in_candidate_is_reported_not_gated(cfg, ans_base):
    base = copy.deepcopy(ans_base)
    del base["metrics"]["tokens_per_question"]
    rep = compare(copy.deepcopy(ans_base), base, cfg)
    assert rep.status == PASS
    assert row(rep, "tokens_per_question").verdict == "no baseline"


# --- invalid comparisons ----------------------------------------------------------------


def test_different_kinds_are_invalid(cfg, ans_base, ret_base):
    rep = compare(ret_base, ans_base, cfg)
    assert rep.status == INVALID
    assert exit_code(rep) == 2
    assert "kind" in " ".join(rep.reasons)


def test_unknown_kind_is_invalid(cfg, ans_base):
    a = copy.deepcopy(ans_base)
    a["kind"] = "bench"
    assert compare(a, copy.deepcopy(a), cfg).status == INVALID


def test_different_question_sets_are_invalid(cfg, ans_base):
    cand = copy.deepcopy(ans_base)
    cand["question_ids"] = ["q001", "q002", "q003", "q004", "q006"]
    rep = compare(cand, ans_base, cfg)
    assert rep.status == INVALID
    assert "question" in " ".join(rep.reasons)


def test_question_set_order_does_not_matter(cfg, ans_base):
    cand = copy.deepcopy(ans_base)
    cand["question_ids"] = list(reversed(cand["question_ids"]))
    assert compare(cand, ans_base, cfg).status == PASS


def test_question_set_falls_back_to_hash_then_counts(cfg, ret_base):
    a, b = copy.deepcopy(ret_base), copy.deepcopy(ret_base)
    for r in (a, b):
        del r["question_ids"]
    a["questions_sha256"], b["questions_sha256"] = "x", "y"
    assert compare(a, b, cfg).status == INVALID
    del a["questions_sha256"], b["questions_sha256"]
    b["metrics"]["hybrid_rerank"]["n"] = 5
    assert compare(a, b, cfg).status == INVALID


def test_unverifiable_question_set_warns(cfg, ans_base):
    a, b = copy.deepcopy(ans_base), copy.deepcopy(ans_base)
    del a["question_ids"], b["question_ids"]
    rep = compare(a, b, cfg)
    assert rep.status == PASS
    assert any("could not verify" in w for w in rep.warnings)


def test_fake_candidate_against_groq_baseline_never_passes(cfg, ans_base):
    cand = copy.deepcopy(ans_base)  # numbers identical: would "pass" if mixing were allowed
    cand["llm"] = "fake"
    rep = compare(cand, ans_base, cfg)
    assert rep.status == INVALID
    assert rep.not_quality
    assert "NOT A QUALITY RESULT" in render(rep)


def test_recorded_candidate_against_groq_baseline_never_passes(cfg, ans_base):
    cand = copy.deepcopy(ans_base)
    cand["llm"] = "recorded"
    assert compare(cand, ans_base, cfg).status == INVALID


def test_groq_candidate_against_fake_baseline_is_invalid(cfg, ans_base):
    base = copy.deepcopy(ans_base)
    base["llm"] = "fake"
    assert compare(copy.deepcopy(ans_base), base, cfg).status == INVALID


def test_fake_against_fake_runs_mechanics_with_banner(cfg, ans_base):
    base = copy.deepcopy(ans_base)
    base["llm"] = "fake"
    worse = load("answer_worse_prompt_groq.json")
    worse["llm"] = "fake"
    rep = compare(worse, base, cfg)
    assert rep.status == BLOCK  # mechanics work
    assert rep.not_quality
    text = render(rep)
    assert "NOT A QUALITY RESULT" in text
    assert text.count("NOT A QUALITY RESULT") >= 2  # banner at top and bottom


def test_corpus_change_is_a_warning(cfg, ans_base):
    cand = copy.deepcopy(ans_base)
    cand["corpus"]["v1.38"] = "newcommit"
    rep = compare(cand, ans_base, cfg)
    assert rep.status == PASS
    assert any("corpus" in w for w in rep.warnings)


# --- rendering --------------------------------------------------------------------------


def test_render_shows_metric_change_and_threshold(cfg, ans_base):
    rep = compare(load("answer_worse_prompt_groq.json"), ans_base, cfg)
    text = render(rep)
    assert "BLOCK" in text
    line = next(ln for ln in text.splitlines() if ln.lstrip().startswith("citation_valid_rate"))
    assert "0.95" in line and "0.4" in line and "-0.55" in line and "0.05" in line
    assert "WORSE" in line
    assert "aaaaaaa" not in text  # only the shas of the files compared
    assert "bbbbbbb" in text and "ccccccc" in text


def test_render_markdown(cfg, ans_base):
    rep = compare(load("answer_worse_prompt_groq.json"), ans_base, cfg)
    md = render(rep, markdown=True)
    assert "| metric |" in md
    assert "**BLOCK**" in md
