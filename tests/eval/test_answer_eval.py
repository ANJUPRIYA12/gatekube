import json
from pathlib import Path

import pytest

from gatekube.eval.answers import (
    compute_metrics,
    load_questions,
    render_markdown,
    run_answer_eval,
    select,
)

FIX = Path(__file__).parents[1] / "fixtures" / "questions"


def resp(
    status="answered",
    answer="x [1].",
    version="v1.37",
    cites=None,
    tokens=(100, 20),
    llm="fake",
    calls=2,
):
    cites = (
        cites
        if cites is not None
        else [
            {
                "n": 1,
                "url": "u",
                "page_path": "tasks/scale.md",
                "anchor": "scaling",
                "heading_path": [],
                "version": version,
            }
        ]
    )
    return {
        "status": status,
        "version": version,
        "answer": answer if status == "answered" else None,
        "citations": cites if status == "answered" else [],
        "closest_sections": [],
        "attempts": 1,
        "check": {"passed": status == "answered", "problems": []},
        "usage": {
            "calls": calls,
            "prompt_tokens": tokens[0],
            "completion_tokens": tokens[1],
            "cached": False,
        },
        "models": {"writer": "w", "checker": "c"},
        "llm": llm,
        "took_ms": 5.0,
    }


def test_load_and_select():
    qs = load_questions(FIX)
    assert [q["id"] for q in qs] == ["q001", "q002", "q003", "q004"]
    assert [q["id"] for q in select(qs, split="dev")] == ["q001", "q002", "q003"]
    assert [q["id"] for q in select(qs, split="holdout")] == ["q004"]
    assert [q["id"] for q in select(qs, kinds=["unanswerable"])] == ["q003"]
    assert [q["id"] for q in select(qs, ids=["q002", "q004"])] == ["q002", "q004"]
    assert len(select(qs, limit=2)) == 2


def test_load_rejects_bad_schema(tmp_path):
    (tmp_path / "a.yaml").write_text("- {id: q1, split: dev}\n")
    with pytest.raises(ValueError):
        load_questions(tmp_path)


def test_load_rejects_duplicate_ids(tmp_path):
    one = (FIX / "sample.yaml").read_text()
    (tmp_path / "a.yaml").write_text(one)
    (tmp_path / "b.yaml").write_text(one)
    with pytest.raises(ValueError, match="duplicate"):
        load_questions(tmp_path)


def by_id(mapping):
    def fn(question, version):
        return mapping[question](version)

    return fn


ANSWERS = {
    "How do I scale a StatefulSet?": lambda v: resp(
        answer="In v1.37 run kubectl scale statefulsets web --replicas=2 [1].", version=v
    ),
    "Which flag turns on the new scaler?": lambda v: resp(
        answer="Use --new-scaler [1].", version=v
    ),  # states the wrong-version fact
    "What is the airspeed of a swallow?": lambda v: resp(status="refused", version=v),
    "What do Secrets hold?": lambda v: resp(status="refused", version=v),  # false refusal
}


def test_metrics_end_to_end(tmp_path):
    qs = load_questions(FIX)
    res = run_answer_eval(qs, by_id(ANSWERS), tmp_path / "state.jsonl", llm="fake")
    assert res.stopped is None and len(res.records) == 4
    m = compute_metrics(res.records)
    assert m["n"] == 4 and m["n_answerable"] == 3 and m["n_unanswerable"] == 1
    assert m["answer_correct_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert m["wrong_version_rate"] == pytest.approx(1 / 2, abs=1e-4)
    assert m["refusal_correct_rate"] == 1.0
    assert m["false_refusal_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert m["citation_valid_rate"] == 1.0
    assert m["fact_recall"] == pytest.approx(1 / 3, abs=1e-4)  # q001 1/1, q002 0/1, q004 refused
    assert m["expected_section_cited_rate"] == pytest.approx(1 / 2, abs=1e-4)
    assert m["p50_latency_ms"] >= 0 and m["p95_latency_ms"] >= m["p50_latency_ms"]
    assert m["tokens_per_question"] == 120.0
    assert m["calls"] == 8


def test_cites_other_version_counts_as_wrong_version(tmp_path):
    qs = select(load_questions(FIX), ids=["q001"])
    bad = {
        "How do I scale a StatefulSet?": lambda v: resp(
            answer="kubectl scale statefulsets a --replicas=1 [1].",
            version=v,
            cites=[
                {
                    "n": 1,
                    "url": "u",
                    "page_path": "tasks/scale.md",
                    "anchor": "scaling",
                    "heading_path": [],
                    "version": "v1.36",
                }
            ],
        )
    }
    res = run_answer_eval(qs, by_id(bad), tmp_path / "s.jsonl", llm="fake")
    m = compute_metrics(res.records)
    assert m["wrong_version_rate"] == 1.0 and m["citation_valid_rate"] == 0.0


def test_resume_skips_done_and_stops_on_budget(tmp_path):
    qs = select(load_questions(FIX), split="dev")
    state = tmp_path / "state.jsonl"
    calls = []

    def first(question, version):
        calls.append(question)
        if len(calls) == 2:
            return resp(status="budget_exhausted", version=version)
        return ANSWERS[question](version)

    r1 = run_answer_eval(qs, first, state, llm="fake")
    assert r1.stopped == "budget_exhausted" and len(r1.records) == 1
    calls.clear()
    r2 = run_answer_eval(qs, by_id(ANSWERS), state, llm="fake")
    assert r2.stopped is None and len(r2.records) == 3
    lines = [json.loads(x) for x in state.read_text().splitlines()]
    assert sorted({x["id"] for x in lines if x["done"]}) == ["q001", "q002", "q003"]


def test_errors_are_retried_on_resume(tmp_path):
    qs = select(load_questions(FIX), ids=["q001"])
    state = tmp_path / "s.jsonl"
    r1 = run_answer_eval(qs, lambda q, v: resp(status="error", version=v), state, llm="fake")
    assert r1.records == [] and r1.errors == 1
    r2 = run_answer_eval(qs, by_id(ANSWERS), state, llm="fake")
    assert len(r2.records) == 1


def test_refuses_to_mix_llm_sources(tmp_path):
    qs = select(load_questions(FIX), ids=["q001"])
    state = tmp_path / "s.jsonl"
    run_answer_eval(qs, by_id(ANSWERS), state, llm="fake")
    with pytest.raises(ValueError, match="fake"):
        run_answer_eval(qs, by_id(ANSWERS), state, llm="groq")


def test_markdown_labels_fake_results():
    md = render_markdown(
        {
            "kind": "answer",
            "llm": "fake",
            "metrics": {"n": 1},
            "measured_at": "t",
            "git_sha": "s",
            "complete": True,
        }
    )
    assert "**" in md.splitlines()[2] and "NOT quality results" in md
    md = render_markdown(
        {
            "kind": "answer",
            "llm": "groq",
            "metrics": {"n": 1},
            "measured_at": "t",
            "git_sha": "s",
            "complete": True,
        }
    )
    assert "NOT quality results" not in md


def test_evaluate_writes_json_and_markdown(tmp_path):
    from gatekube.eval.answers import evaluate
    from gatekube.settings import Settings

    out = evaluate(
        FIX,
        tmp_path,
        run="t1",
        split="dev",
        ask=by_id(ANSWERS),
        llm="fake",
        settings=Settings(_env_file=None),
    )
    data = json.loads(out["json"].read_text())
    assert data["kind"] == "answer" and data["llm"] == "fake" and data["complete"] is True
    assert set(data) >= {"kind", "measured_at", "git_sha", "llm", "corpus", "metrics", "notes"}
    assert data["corpus"]["v1.38"] and len(data["corpus"]["v1.38"]) == 40
    assert "NOT quality" in data["notes"]
    assert data["settings"]["writer_prompt_sha256"]
    assert "NOT quality results" in out["md"].read_text()
    assert (tmp_path / "answer-state-t1.jsonl").exists()
