"""gatekube command line."""

from __future__ import annotations

import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from gatekube.settings import get_settings

app = typer.Typer(no_args_is_help=True, add_completion=False)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _store():
    from gatekube.db.store import Store

    s = get_settings()
    st = Store(s.database_url, dim=s.embed_dim)
    st.migrate()
    return st


@app.command()
def fetch() -> None:
    """Download the pinned docs for every version into data/raw/."""
    from gatekube.ingest.sources import doc_files, load_sources
    from gatekube.ingest.sources import fetch as do_fetch

    s = get_settings()
    for version, src in load_sources(s.sources_file).items():
        vdir = do_fetch(src, Path(s.data_dir))
        typer.echo(f"{version} {src.commit[:12]} pages={len(doc_files(vdir))}")


@app.command()
def index(out: Path = Path("eval/results")) -> None:
    """Split, fingerprint, store and embed all versions. Re-running skips unchanged text."""
    from gatekube.ingest.indexer import build_index
    from gatekube.models.loader import get_embedder

    s = get_settings()
    store = _store()
    report = build_index(store, get_embedder(), Path(s.data_dir), s.sources_file)
    report.update(
        measured_at=_now(),
        embed_model=s.embed_model,
        machine=platform.machine(),
        cpus=__import__("os").cpu_count(),
    )
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"index-{report['measured_at'][:10]}-{report['embedded_now']}new.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    typer.echo(json.dumps(report, indent=2))
    typer.echo(f"saved {path}")


@app.command("search")
def search_cmd(query: str, version: str = "v1.38", mode: str = "hybrid_rerank") -> None:
    """Search one version and print the top sections."""
    from gatekube.models.loader import get_embedder, get_reranker
    from gatekube.search.retrieve import search

    hits = search(_store(), get_embedder(), get_reranker(), query, version, mode, get_settings())
    for h in hits:
        typer.echo(f"{h.score:8.4f}  {h.section.url}")


@app.command("eval-retrieval")
def eval_retrieval(
    questions: Path = Path("eval/questions"),
    ids: str = typer.Option("q001-q050", help="range like q001-q050, or comma list"),
    out: Path = Path("eval/results"),
) -> None:
    """Compare keyword / vector / hybrid / hybrid_rerank by hit@5 on the questions."""
    from gatekube.eval.questions import load_questions
    from gatekube.eval.retrieval import git_sha, run, to_markdown
    from gatekube.ingest.sources import load_sources
    from gatekube.models.loader import get_embedder, get_reranker
    from gatekube.search.retrieve import MODES

    s = get_settings()
    qs = [q for q in load_questions(questions) if _id_selected(q["id"], ids)]
    qs = [q for q in qs if q["kind"] != "unanswerable"]
    if not qs:
        raise typer.Exit("no answerable questions selected")
    res = run(_store(), get_embedder(), get_reranker(), qs, MODES, s)
    checks = sorted({q.get("check", "unknown") for q in qs})
    res.update(
        kind="retrieval",
        measured_at=_now(),
        git_sha=git_sha(),
        llm="none",
        corpus={v: src.commit for v, src in load_sources(s.sources_file).items()},
        n_questions=len(qs),
        ids=ids,
        question_check=",".join(checks),
        embed_model=s.embed_model,
        rerank_model=s.rerank_model,
        machine=f"{platform.machine()}, {__import__('os').cpu_count()} CPUs, "
        "cloud dev container (not the 512 MB target)",
        notes="hit@5 = share of questions with an expected (page, anchor) in the top 5",
    )
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"retrieval-{res['measured_at'][:10]}"
    stem.with_suffix(".json").write_text(json.dumps(res, indent=2) + "\n")
    stem.with_suffix(".md").write_text(to_markdown(res))
    typer.echo(to_markdown(res))


def _id_selected(qid: str, spec: str) -> bool:
    for part in spec.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            if lo <= qid <= hi:
                return True
        elif qid == part:
            return True
    return False


def _csv(v: str) -> list[str] | None:
    items = [x.strip() for x in v.split(",") if x.strip()]
    return items or None


@app.command("eval-answers")
def eval_answers(
    split: str = typer.Option("dev", help="dev | holdout | all"),
    ids: str = typer.Option("", help="comma-separated question ids, e.g. q001,q002"),
    kinds: str = typer.Option("", help="ordinary,version_diff,unanswerable"),
    limit: int = typer.Option(0, help="run at most N questions (0 = all selected)"),
    run: str = typer.Option("", help="run name; the same name resumes (default: <split>-<llm>)"),
    questions_dir: Path = Path("eval/questions"),
    out: Path = Path("eval/results"),
) -> None:
    """Answer test questions, grade them, write eval/results/answer-<run>.json and .md.

    Resumable: finished questions are skipped; a run stops when the daily "tests" budget
    is used up and continues on the next call with the same --run.
    """
    import psycopg

    from gatekube.answer.graph import Answerer
    from gatekube.eval.answers import evaluate
    from gatekube.llm.client import get_llm_client
    from gatekube.models.loader import get_embedder, get_reranker
    from gatekube.search.retrieve import search

    s = get_settings()
    store = _store()
    emb, rr = get_embedder(), get_reranker()

    def pool(q: str, v: str, n: int, cand: int):
        wide = s.model_copy(
            update={
                "keyword_k": max(s.keyword_k, cand),
                "vector_k": max(s.vector_k, cand),
                "rerank_candidates": cand,
            }
        )
        return search(store, emb, rr, q, v, "hybrid_rerank", wide, top_n=n)

    llm = get_llm_client(s, conn=psycopg.connect(s.database_url, autocommit=True))
    answerer = Answerer(s, llm, pool)
    run_name = run or f"{split}-{llm.source}"
    out_files = evaluate(
        questions_dir,
        out,
        run=run_name,
        ask=lambda q, v: answerer.ask(q, v, purpose="tests"),
        llm=llm.source,
        settings=s,
        split=None if split == "all" else split,
        ids=_csv(ids),
        kinds=_csv(kinds),
        limit=limit or None,
        log=typer.echo,
    )
    res = out_files["result"]
    if llm.source != "groq":
        typer.echo(f"NOTE: llm={llm.source} -- these are NOT quality results.")
    typer.echo(json.dumps(res["metrics"], indent=2))
    if res.get("stopped"):
        typer.echo(f"stopped: {res['stopped']}; pending {len(res['pending'])} questions")
    typer.echo(f"saved {out_files['json']} and {out_files['md']}")


@app.command()
def gate(
    candidate: Annotated[Path, typer.Option(help="result JSON of the change being tested")],
    baseline: Annotated[Path, typer.Option(help="result JSON of the live version")],
    config: Annotated[Path, typer.Option(help="thresholds")] = Path("config/gate.yaml"),
    summary: Annotated[Path | None, typer.Option(help="also append Markdown here")] = None,
) -> None:
    """Block (exit 1) if the candidate is worse than the baseline; exit 2 if not comparable."""
    from gatekube.gate import compare, exit_code, load_config, load_result, render

    rep = compare(load_result(candidate), load_result(baseline), load_config(config))
    typer.echo(render(rep))
    if summary is not None:
        with summary.open("a") as f:
            f.write(render(rep, markdown=True) + "\n")
    raise typer.Exit(exit_code(rep))


@app.command("gate-questions")
def gate_questions(
    questions: Annotated[Path, typer.Option(help="question YAML folder")] = Path("eval/questions"),
    config: Annotated[Path, typer.Option()] = Path("config/gate.yaml"),
    sep: Annotated[str, typer.Option(help="separator between ids")] = "\n",
) -> None:
    """Print the fixed dev question ids the answer gate runs (never holdout)."""
    from gatekube.gate import load_config, load_questions, select_gate_questions

    ids = select_gate_questions(load_questions(questions), load_config(config))
    typer.echo(sep.join(ids))


# --- multi-day full run and the shared daily Groq test budget (phase 3) -----------------

full_run_app = typer.Typer(no_args_is_help=True, help="The 80-question dev run, over days.")
budget_app = typer.Typer(no_args_is_help=True, help="Daily Groq test-call ledger.")
app.add_typer(full_run_app, name="full-run")
app.add_typer(budget_app, name="budget")

CODE_UNDER_TEST = (
    "prompts",
    "src/gatekube/llm",
    "src/gatekube/answer",
    "src/gatekube/search",
    "src/gatekube/settings.py",
    "config",
)


def _read_json(p: Path) -> dict | None:
    return json.loads(p.read_text()) if p.exists() else None


def _write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n")


@full_run_app.command("plan")
def full_run_plan(
    state: Annotated[Path, typer.Option()],
    max_questions: Annotated[int, typer.Option(help="questions allowed today")],
    git_sha: Annotated[str, typer.Option()],
    questions: Annotated[Path, typer.Option()] = Path("eval/questions"),
) -> None:
    """Start (or continue) the run and print today's question ids, comma-separated."""
    from gatekube.fullrun import code_fingerprint, new_state, next_slice
    from gatekube.gate import load_questions

    fp = code_fingerprint(list(CODE_UNDER_TEST))
    st = _read_json(state)
    if st is not None and st.get("code_fingerprint") != fp:
        typer.echo("code under test changed since the run started: starting a new run", err=True)
        st = None
    if st is None:
        dev = [q["id"] for q in load_questions(questions) if q.get("split") == "dev"]
        st = new_state(dev, git_sha=git_sha, code_fp=fp, now=_now())
        for old in state.parent.glob("slice-*.json"):
            old.unlink()
    _write_json(state, st)
    typer.echo(",".join(next_slice(st, max_questions)))


@full_run_app.command("record")
def full_run_record(
    state: Annotated[Path, typer.Option()],
    ids: Annotated[str, typer.Option(help="comma-separated ids that were run")],
    result: Annotated[Path, typer.Option()],
) -> None:
    """Add a finished slice to the run (the result file is copied next to the state)."""
    import shutil

    from gatekube.fullrun import record_slice

    st = json.loads(state.read_text())
    dest = state.parent / f"slice-{len(st['slices']) + 1:02d}.json"
    record_slice(st, ids.split(","), dest.name, json.loads(result.read_text()))
    shutil.copyfile(result, dest)
    _write_json(state, st)
    done = sum(len(s["ids"]) for s in st["slices"])
    typer.echo(f"recorded {dest.name}: {done}/{len(st['question_ids'])} questions done")


@full_run_app.command("status")
def full_run_status(state: Annotated[Path, typer.Option()]) -> None:
    """Print `complete=true|false` (GITHUB_OUTPUT format)."""
    from gatekube.fullrun import is_complete

    st = _read_json(state)
    typer.echo(f"complete={'true' if st and is_complete(st) else 'false'}")


@full_run_app.command("merge")
def full_run_merge(
    state: Annotated[Path, typer.Option()],
    out: Annotated[Path, typer.Option()],
) -> None:
    """Merge a complete run's slices into one answer result file."""
    from gatekube.fullrun import is_complete, merge_slices

    st = json.loads(state.read_text())
    if not is_complete(st):
        typer.echo("run is not complete yet", err=True)
        raise typer.Exit(3)
    results = [json.loads((state.parent / s["result"]).read_text()) for s in st["slices"]]
    merged = merge_slices(results, git_sha=st["git_sha"], now=_now())
    merged["full_run"] = {k: st[k] for k in ("started_at", "code_fingerprint")}
    _write_json(out, merged)
    typer.echo(f"saved {out}")


@budget_app.command("remaining")
def budget_remaining(
    ledger: Annotated[Path, typer.Option()],
    cap: Annotated[int | None, typer.Option(help="default: LLM_DAILY_BUDGET_TESTS")] = None,
) -> None:
    """Print how many test calls per model are left today (UTC)."""
    from gatekube.fullrun import remaining_calls

    cap = get_settings().llm_daily_budget_tests if cap is None else cap
    typer.echo(remaining_calls(_read_json(ledger), _now()[:10], cap))


@budget_app.command("charge")
def budget_charge(
    ledger: Annotated[Path, typer.Option()],
    result: Annotated[Path, typer.Option()],
    worst_per_question: Annotated[int, typer.Option()] = 2,
) -> None:
    """Charge the calls a finished run used to today's ledger."""
    from gatekube.fullrun import calls_used, charge

    r = json.loads(result.read_text())
    n = len(r.get("question_ids") or []) or int((r.get("metrics") or {}).get("n", 0))
    used = calls_used(r, n_questions=n, worst_per_question=worst_per_question)
    led = charge(_read_json(ledger), _now()[:10], used)
    _write_json(ledger, led)
    typer.echo(f"charged {used} calls; today {led['date']} total {led['calls']}")


@app.command("promote-baseline")
def promote_baseline(
    result: Annotated[Path, typer.Argument(help="a real result JSON measured on main")],
    dest: Annotated[Path, typer.Option()] = Path("eval/baselines"),
) -> None:
    """Make a real result from main the live baseline (eval/baselines/live-<kind>.json)."""
    import os
    import subprocess

    from gatekube.gate import PromotionError, load_result, promote

    def git(*a: str) -> str:
        cmd = ["git", *a]
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603

    branch = os.environ.get("GITHUB_REF_NAME") or git("rev-parse", "--abbrev-ref", "HEAD")
    try:
        out = promote(load_result(result), branch, git("rev-parse", "HEAD"), dest, _now())
    except PromotionError as e:
        typer.echo(f"refused: {e}", err=True)
        raise typer.Exit(1) from e
    typer.echo(f"promoted {result} -> {out}; commit it on main with the result file")


if __name__ == "__main__":
    app()
