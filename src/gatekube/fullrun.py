"""The full 80-question dev run, spread over days, and the shared daily Groq test budget.

Why: Groq's free tier allows 100 requests/day per model and the brief gives tests 60 of them.
A question can cost the writer model 2 calls (first try + one retry with a wider search), so
one day fits about 30 questions and the 80-question run needs about 3 days.

State (a small JSON file carried between days by the workflow) lists the questions, the
slices already run and a fingerprint of the code under test. If the code changes mid-run the
workflow starts a new run, because slices from different code are not one measurement.

The ledger is {"date": "YYYY-MM-DD", "calls": n}: test calls charged today against the 60,
counted as the most calls made on any one model (conservative). Every Groq-using workflow
reads it before running and charges it after.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

PERCENTILE_KEYS = ("p50_latency_ms", "p95_latency_ms", "p99_latency_ms")


# --- state -------------------------------------------------------------------------------


def code_fingerprint(paths: list[str | Path]) -> str:
    """sha256 over every file (path + bytes) under the given files/folders, in sorted order."""
    h = hashlib.sha256()
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += [f for f in p.rglob("*") if f.is_file() and "__pycache__" not in f.parts]
        elif p.is_file():
            files.append(p)
    for f in sorted(files, key=lambda x: x.as_posix()):
        h.update(f.as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def new_state(question_ids: list[str], git_sha: str, code_fp: str, now: str) -> dict:
    return {
        "started_at": now,
        "git_sha": git_sha,
        "code_fingerprint": code_fp,
        "question_ids": list(question_ids),
        "slices": [],
    }


def done_ids(state: dict) -> list[str]:
    return [i for s in state["slices"] for i in s["ids"]]


def is_complete(state: dict) -> bool:
    return set(done_ids(state)) >= set(state["question_ids"])


def next_slice(state: dict, max_questions: int) -> list[str]:
    done = set(done_ids(state))
    todo = [i for i in state["question_ids"] if i not in done]
    return todo[: max(0, max_questions)]


def record_slice(state: dict, ids: list[str], result_file: str, result: dict) -> None:
    got = result.get("question_ids")
    if got is not None and sorted(got) != sorted(ids):
        raise ValueError(f"slice result covers different questions than planned: {got} vs {ids}")
    llms = {s["llm"] for s in state["slices"]}
    if llms and result.get("llm") not in llms:
        raise ValueError(f"slice llm={result.get('llm')!r} differs from earlier slices {llms}")
    state["slices"].append(
        {
            "ids": list(ids),
            "result": result_file,
            "llm": result.get("llm"),
            "measured_at": result.get("measured_at"),
        }
    )


# --- merging -----------------------------------------------------------------------------


def merge_slices(results: list[dict], git_sha: str, now: str) -> dict:
    """One answer result from the daily slices.

    Rates and averages are weighted by each slice's question count (or by
    metrics.denominators[metric] when the runner provides it). Latency percentiles cannot be
    pooled from summaries, so the merged value is the MAX of the slices: an upper bound.
    """
    if not results:
        raise ValueError("no slices to merge")
    llms = {r.get("llm") for r in results}
    if len(llms) != 1:
        raise ValueError(f"cannot merge slices with different llm sources: {llms}")
    kinds = {r.get("kind") for r in results}
    if kinds != {"answer"}:
        raise ValueError(f"can only merge answer results, got {kinds}")

    ids = [i for r in results for i in r.get("question_ids", [])]
    keys = sorted({k for r in results for k in (r.get("metrics") or {})} - {"denominators"})
    merged: dict = {}
    for k in keys:
        vals = []
        for r in results:
            m = r.get("metrics") or {}
            v = m.get(k)
            if isinstance(v, bool) or not isinstance(v, int | float):
                continue
            w = (m.get("denominators") or {}).get(k, len(r.get("question_ids", [])) or 1)
            vals.append((float(v), float(w)))
        if not vals:
            continue
        if k in PERCENTILE_KEYS:
            merged[k] = max(v for v, _ in vals)
        else:
            tw = sum(w for _, w in vals)
            merged[k] = sum(v * w for v, w in vals) / tw if tw else None

    usage: dict = {}
    for r in results:
        for model, n in ((r.get("usage") or {}).get("calls_by_model") or {}).items():
            usage[model] = usage.get(model, 0) + n

    first = results[0]
    return {
        "kind": "answer",
        "measured_at": now,
        "git_sha": git_sha,
        "llm": first.get("llm"),
        "corpus": first.get("corpus"),
        "question_ids": ids,
        "metrics": merged,
        "usage": {"calls_by_model": usage} if usage else {},
        "merge": {
            "slices": len(results),
            "slice_measured_at": [r.get("measured_at") for r in results],
            "method": "weighted mean by questions (or denominators); percentiles = max",
        },
        "notes": (
            f"Full dev run merged from {len(results)} daily slices. Rates are weighted by "
            "question counts. Latency percentiles are the max over slices (an upper bound, "
            "not percentiles of the pooled sample)."
            + (
                " NOT A QUALITY RESULT: llm=" + str(first.get("llm")) + "."
                if first.get("llm") in ("fake", "recorded")
                else ""
            )
        ),
    }


# --- daily Groq test budget --------------------------------------------------------------


def remaining_calls(ledger: dict | None, today: str, cap: int) -> int:
    if not ledger or ledger.get("date") != today:
        return cap
    return max(0, cap - int(ledger.get("calls", 0)))


def charge(ledger: dict | None, today: str, calls: int) -> dict:
    used = ledger["calls"] if ledger and ledger.get("date") == today else 0
    return {"date": today, "calls": used + int(calls)}


def calls_used(result: dict, n_questions: int, worst_per_question: int) -> int:
    """Calls to charge for a run: max per model if reported, else total, else worst case."""
    if result.get("llm") != "groq":
        return 0
    usage = result.get("usage") or {}
    by_model = usage.get("calls_by_model")
    if isinstance(by_model, dict) and by_model:
        return int(max(by_model.values()))
    if isinstance(usage.get("calls"), int):
        return usage["calls"]
    return n_questions * worst_per_question
