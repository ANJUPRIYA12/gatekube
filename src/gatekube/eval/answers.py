"""Answer evaluation: run test questions through the answer flow, grade, write results.

Resumable: every finished question is appended to a state file (JSONL). A run that hits the
daily model budget stops and continues next time, skipping finished ids, so the full 80
dev questions can be spread over 2-3 days of the 60-call "tests" budget.

Grading is deterministic (no model judge) — see docs/decisions/0014-answer-grading.md:
  a fact counts as stated when its tokens appear in order in the answer (placeholders such as
  <name> match 1-3 tokens), or when >= 80% of its content words appear anywhere in it.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import subprocess
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml

AskFn = Callable[[str, str], dict]
KINDS = ("ordinary", "version_diff", "unanswerable")
SPLITS = ("dev", "holdout")
REQUIRED = ("id", "split", "kind", "version", "question", "expected", "answer_facts")
COVERAGE = 0.8
STOP = frozenset(
    "a an the of to in on for and or is are be by it its this that with as at from you your "
    "can will do does use using".split()
)
_TOKEN = re.compile(r"<[^>]+>|[a-z0-9]+")
DONE_STATUSES = ("answered", "refused")
FAKE_BANNER = (
    "**These results come from the {llm} model client. They are NOT quality results and must "
    "not be reported as such.**"
)


# ---------------------------------------------------------------- questions


def load_questions(directory: str | Path) -> list[dict]:
    qs: list[dict] = []
    for p in sorted(Path(directory).glob("*.yaml")):
        data = yaml.safe_load(p.read_text()) or []
        if not isinstance(data, list):
            raise ValueError(f"{p}: expected a list of questions")
        for q in data:
            missing = [k for k in REQUIRED if k not in q]
            if missing:
                raise ValueError(f"{p}: {q.get('id', '?')} is missing {missing}")
            if q["kind"] not in KINDS or q["split"] not in SPLITS:
                raise ValueError(f"{p}: {q['id']} has a bad kind or split")
            q.setdefault("wrong_version_facts", [])
            qs.append(q)
    ids = [q["id"] for q in qs]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise ValueError(f"duplicate question ids: {dupes}")
    return sorted(qs, key=lambda q: q["id"])


def select(
    qs: list[dict],
    split: str | None = None,
    ids: Iterable[str] | None = None,
    kinds: Iterable[str] | None = None,
    limit: int | None = None,
) -> list[dict]:
    out = qs
    if split:
        out = [q for q in out if q["split"] == split]
    if ids:
        want = set(ids)
        out = [q for q in out if q["id"] in want]
    if kinds:
        want_k = set(kinds)
        out = [q for q in out if q["kind"] in want_k]
    return out[:limit] if limit else out


# ---------------------------------------------------------------- grading


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def fact_in(fact: str, answer: str) -> bool:
    ft, at = tokens(fact), tokens(answer or "")
    if not ft or not at:
        return False
    parts = [r"\S+(?: \S+){0,2}" if t.startswith("<") else re.escape(t) for t in ft]
    if re.search(r"(?:^| )" + " ".join(parts) + r"(?: |$)", " ".join(at)):
        return True
    content = [t for t in ft if not t.startswith("<") and t not in STOP]
    if not content:
        return False
    have = set(at)
    return sum(t in have for t in content) / len(content) >= COVERAGE


def grade(q: dict, r: dict) -> dict:
    answered = r["status"] == "answered"
    answer = r.get("answer") or ""
    cites = r.get("citations") or []
    facts = [fact_in(f, answer) for f in q.get("answer_facts") or []] if answered else []
    expected = {(e["page_path"], e.get("anchor", "")) for e in q.get("expected") or []}
    cited = {(c["page_path"], c.get("anchor", "")) for c in cites}
    other_version = [c for c in cites if c.get("version", q["version"]) != q["version"]]
    wrong_fact = answered and any(fact_in(f, answer) for f in q.get("wrong_version_facts") or [])
    return {
        "facts_matched": facts,
        "correct": bool(answered and q["kind"] != "unanswerable" and facts and all(facts)),
        "cites_other_version": bool(other_version),
        "states_wrong_version_fact": bool(wrong_fact),
        "wrong_version": bool(answered and (other_version or wrong_fact)),
        "citations_valid": bool(
            answered and cites and not other_version and (r.get("check") or {}).get("passed")
        ),
        "expected_cited": bool(answered and expected & cited),
    }


# ---------------------------------------------------------------- running


@dataclass
class RunResult:
    records: list[dict] = field(default_factory=list)  # finished questions, in question order
    stopped: str | None = None  # "budget_exhausted" when the daily budget ran out
    errors: int = 0
    pending: list[str] = field(default_factory=list)


def _read_state(path: Path) -> dict[str, dict]:
    done: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("done"):
                    done[rec["id"]] = rec
    return done


def run_answer_eval(
    questions: list[dict],
    ask: AskFn,
    state_path: str | Path,
    llm: str,
    log: Callable[[str], None] = lambda _: None,
) -> RunResult:
    state_path = Path(state_path)
    state = _read_state(state_path)
    sources = {r.get("llm") for r in state.values()}
    if sources and sources != {llm}:
        raise ValueError(
            f"state file {state_path} holds results from {sorted(map(str, sources))}; this run "
            f"uses {llm!r}. Never mix them: use another --run name."
        )
    state_path.parent.mkdir(parents=True, exist_ok=True)
    res = RunResult()
    for q in questions:
        if q["id"] in state:
            continue
        t0 = time.perf_counter()
        r = ask(q["question"], q["version"])
        latency = (time.perf_counter() - t0) * 1000
        if r["status"] == "budget_exhausted":
            res.stopped = "budget_exhausted"
            log(f"{q['id']}: daily budget used up — stopping; re-run tomorrow to continue")
            break
        rec = {
            "id": q["id"],
            "kind": q["kind"],
            "split": q["split"],
            "version": q["version"],
            "status": r["status"],
            "answer": r.get("answer"),
            "citations": r.get("citations"),
            "attempts": r.get("attempts"),
            "check": r.get("check"),
            "usage": r.get("usage"),
            "models": r.get("models"),
            "llm": r.get("llm", llm),
            "latency_ms": round(latency, 1),
            "done": r["status"] in DONE_STATUSES,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        if rec["llm"] != llm:
            raise ValueError(f"answer came from {rec['llm']!r}, run declared {llm!r}")
        rec.update(grade(q, r))
        with state_path.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if rec["done"]:
            state[q["id"]] = rec
        else:
            res.errors += 1
        log(f"{q['id']} {q['kind']:<12} {r['status']:<10} {latency:7.0f} ms")
    res.records = [state[q["id"]] for q in questions if q["id"] in state]
    res.pending = [q["id"] for q in questions if q["id"] not in state]
    return res


# ---------------------------------------------------------------- metrics


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    k = max(0, math.ceil(p / 100 * len(xs)) - 1)  # nearest-rank
    return round(xs[k], 1)


def compute_metrics(records: list[dict]) -> dict:
    ans = [r for r in records if r["kind"] != "unanswerable"]
    una = [r for r in records if r["kind"] == "unanswerable"]
    answered = [r for r in records if r["status"] == "answered"]
    answered_ans = [r for r in ans if r["status"] == "answered"]
    tokens_ = [
        (r["usage"] or {}).get("prompt_tokens", 0) + (r["usage"] or {}).get("completion_tokens", 0)
        for r in records
    ]
    calls = [(r["usage"] or {}).get("calls", 0) for r in records]
    by_kind = {}
    for k in KINDS:
        rs = [r for r in records if r["kind"] == k]
        if rs:
            by_kind[k] = {
                "n": len(rs),
                "answered": sum(r["status"] == "answered" for r in rs),
                "refused": sum(r["status"] == "refused" for r in rs),
                "correct": sum(r["correct"] for r in rs),
                "wrong_version": sum(r["wrong_version"] for r in rs),
            }
    return {
        "n": len(records),
        "n_answerable": len(ans),
        "n_unanswerable": len(una),
        "answer_correct_rate": _rate(sum(r["correct"] for r in ans), len(ans)),
        # mean share of answer_facts stated, over answerable questions (refused = 0):
        # a smoother signal than all-or-nothing answer_correct_rate
        "fact_recall": round(
            statistics.fmean(
                (sum(r["facts_matched"]) / len(r["facts_matched"])) if r["facts_matched"] else 0.0
                for r in ans
            ),
            4,
        )
        if ans
        else None,
        "citation_valid_rate": _rate(sum(r["citations_valid"] for r in answered), len(answered)),
        "expected_section_cited_rate": _rate(
            sum(r["expected_cited"] for r in answered_ans), len(answered_ans)
        ),
        "wrong_version_rate": _rate(sum(r["wrong_version"] for r in answered), len(answered)),
        "refusal_correct_rate": _rate(sum(r["status"] == "refused" for r in una), len(una)),
        "false_refusal_rate": _rate(sum(r["status"] == "refused" for r in ans), len(ans)),
        "p50_latency_ms": _pct([r["latency_ms"] for r in records], 50),
        "p95_latency_ms": _pct([r["latency_ms"] for r in records], 95),
        "tokens_per_question": round(statistics.fmean(tokens_), 1) if tokens_ else None,
        "calls": sum(calls),
        "calls_per_question": round(statistics.fmean(calls), 2) if calls else None,
        "widened_rate": _rate(sum((r.get("attempts") or 1) > 1 for r in records), len(records)),
        "by_kind": by_kind,
    }


# ---------------------------------------------------------------- output


def git_sha() -> str:
    try:
        return subprocess.run(  # noqa: S603
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def build_result(
    run: str,
    records: list[dict],
    res: RunResult,
    llm: str,
    corpus: dict,
    selection: dict,
    settings_snapshot: dict,
) -> dict:
    complete = not res.pending
    notes = []
    if llm != "groq":
        notes.append(f"llm={llm}: NOT quality results (pipeline mechanics only).")
    if not complete:
        notes.append(
            f"incomplete: {len(res.pending)} of {len(res.pending) + len(records)} "
            "questions not yet run (resume with the same --run)."
        )
    return {
        "kind": "answer",
        "measured_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_sha": git_sha(),
        "llm": llm,
        "corpus": corpus,
        "run": run,
        "selection": selection,
        "complete": complete,
        "pending": res.pending,
        "settings": settings_snapshot,
        "metrics": compute_metrics(records),
        "notes": " ".join(notes),
        "questions": [
            {
                k: r[k]
                for k in (
                    "id",
                    "kind",
                    "split",
                    "version",
                    "status",
                    "correct",
                    "wrong_version",
                    "expected_cited",
                    "facts_matched",
                    "attempts",
                    "latency_ms",
                    "answer",
                    "citations",
                    "usage",
                )
            }
            for r in records
        ],
    }


def render_markdown(result: dict) -> str:
    m = result["metrics"]
    lines = [f"# Answer eval — run `{result.get('run', '?')}`", ""]
    if result["llm"] != "groq":
        lines += [FAKE_BANNER.format(llm=result["llm"]), ""]
    else:
        lines += [f"Model client: {result['llm']}", ""]
    lines += [
        f"- measured_at: {result['measured_at']}  git_sha: `{result['git_sha']}`",
        f"- complete: {result['complete']}",
        "",
        "| metric | value |",
        "|---|---|",
    ]
    for k, v in m.items():
        if k != "by_kind":
            lines.append(f"| {k} | {'not measured' if v is None else v} |")
    if m.get("by_kind"):
        lines += [
            "",
            "| kind | n | answered | refused | correct | wrong_version |",
            "|---|---|---|---|---|---|",
        ]
        for k, b in m["by_kind"].items():
            lines.append(
                f"| {k} | {b['n']} | {b['answered']} | {b['refused']} | {b['correct']} "
                f"| {b['wrong_version']} |"
            )
    lines += ["", "Grading method: docs/decisions/0014-answer-grading.md", ""]
    return "\n".join(lines)


def _sha256_file(path: str) -> str | None:
    import hashlib

    from gatekube.answer.prompts import REPO_ROOT

    p = Path(path)
    if not p.is_absolute() and not p.exists():
        p = REPO_ROOT / path
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def settings_snapshot(s) -> dict:
    """What the quality gate needs to know changed: models, prompts, search sizes."""
    return {
        "writer_model": s.writer_model,
        "checker_model": s.checker_model,
        "backup_writer_model": s.backup_writer_model,
        "writer_prompt_path": s.writer_prompt_path,
        "checker_prompt_path": s.checker_prompt_path,
        "writer_prompt_sha256": _sha256_file(s.writer_prompt_path),
        "checker_prompt_sha256": _sha256_file(s.checker_prompt_path),
        "top_n": s.top_n,
        "widen_top_n": s.widen_top_n,
        "widen_candidates": s.widen_candidates,
        "llm_target_tokens_per_call": s.llm_target_tokens_per_call,
    }


def evaluate(
    questions_dir: str | Path,
    out_dir: str | Path,
    run: str,
    ask: AskFn,
    llm: str,
    settings,
    split: str | None = "dev",
    ids: list[str] | None = None,
    kinds: list[str] | None = None,
    limit: int | None = None,
    log: Callable[[str], None] = lambda _: None,
) -> dict:
    from gatekube.ingest.sources import load_sources

    out_dir = Path(out_dir)
    qs = select(load_questions(questions_dir), split=split, ids=ids, kinds=kinds, limit=limit)
    if not qs:
        raise ValueError("no questions selected")
    res = run_answer_eval(qs, ask, out_dir / f"answer-state-{run}.jsonl", llm=llm, log=log)
    corpus = {v: src.commit for v, src in load_sources(_resolve(settings.sources_file)).items()}
    selection = {"split": split, "ids": ids, "kinds": kinds, "limit": limit, "n": len(qs)}
    result = build_result(
        run, res.records, res, llm, corpus, selection, settings_snapshot(settings)
    )
    result["stopped"] = res.stopped
    result["errors"] = res.errors
    jpath, mpath = out_dir / f"answer-{run}.json", out_dir / f"answer-{run}.md"
    jpath.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    mpath.write_text(render_markdown(result))
    return {"json": jpath, "md": mpath, "result": result}


def _resolve(path: str) -> Path:
    from gatekube.answer.prompts import REPO_ROOT

    p = Path(path)
    return p if p.is_absolute() or p.exists() else REPO_ROOT / path
