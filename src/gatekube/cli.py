"""gatekube command line."""

from __future__ import annotations

import json
import platform
from datetime import UTC, datetime
from pathlib import Path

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


if __name__ == "__main__":
    app()
