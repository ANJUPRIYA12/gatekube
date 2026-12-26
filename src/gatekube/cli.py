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


if __name__ == "__main__":
    app()
