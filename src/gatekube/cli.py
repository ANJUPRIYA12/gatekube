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
    from gatekube.ingest.corpus import select_versions
    from gatekube.ingest.sources import doc_files, load_sources
    from gatekube.ingest.sources import fetch as do_fetch

    s = get_settings()
    sources = load_sources(s.sources_file)
    for version in select_versions(sources, s.index_versions):
        src = sources[version]
        vdir = do_fetch(src, Path(s.data_dir))
        typer.echo(f"{version} {src.commit[:12]} pages={len(doc_files(vdir))}")


@app.command()
def index(out: Path = Path("eval/results")) -> None:
    """Split, fingerprint, store and embed all versions. Re-running skips unchanged text."""
    from gatekube.ingest.indexer import build_index
    from gatekube.models.loader import get_embedder

    s = get_settings()
    store = _store()
    report = build_index(
        store,
        get_embedder(),
        Path(s.data_dir),
        s.sources_file,
        versions=s.index_versions,
        page_globs=s.index_page_globs,
    )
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


# ---------- Kafka page updates (phase 4) ----------


def _log_setup() -> None:
    import logging

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@app.command()
def poll(
    version: list[str] = typer.Option(None, "--version", help="Only these versions (repeat)."),
    since_commit: str = typer.Option(None, help="Diff from this commit instead of saved state."),
    to_commit: str = typer.Option(None, help="Diff to this commit instead of the branch head."),
    dry_run: bool = typer.Option(False, help="Print messages; publish nothing, save nothing."),
) -> None:
    """Publish one Kafka message per docs page changed since the last poll."""
    from gatekube.ingest.corpus import page_filter
    from gatekube.ingest.sources import load_sources
    from gatekube.updates import wiring
    from gatekube.updates.bus import InMemoryBroker
    from gatekube.updates.poller import GitCli
    from gatekube.updates.poller import poll as do_poll

    _log_setup()
    s = get_settings()
    if dry_run:
        producer, state = InMemoryBroker().producer(), _NoState()
    else:
        from gatekube.updates.kafka import KafkaProducer

        wiring.ensure(s)
        producer, state = KafkaProducer(s.kafka_bootstrap, "gatekube-poller"), _store()
    msgs = do_poll(
        load_sources(s.sources_file),
        GitCli(Path(s.data_dir)),
        state,
        producer,
        s.kafka_topic_updates,
        now=_now(),
        versions=version or list(s.index_versions) or None,
        since=since_commit,
        to=to_commit,
        save_state=not dry_run,
        page_filter=page_filter(s.index_page_globs),
    )
    for m in msgs:
        typer.echo(f"{m.action:6} {m.key} {m.to_commit[:12]} id={m.message_id[:12]}")
    typer.echo(f"{'would publish' if dry_run else 'published'} {len(msgs)} message(s)")


class _NoState:
    def poller_head(self, version):
        return None

    def set_poller_head(self, version, commit):
        pass


@app.command()
def consume(
    max_messages: int = typer.Option(None, help="Stop after this many messages."),
    idle_exit: int = typer.Option(None, help="Stop after this many empty 1-second polls."),
    metrics_port: int = typer.Option(None, help="Serve /metrics here (0 = off)."),
) -> None:
    """Apply page-update messages: idempotent, 3 attempts with back-off, then the DLQ."""
    import signal
    import threading

    from gatekube import observability as obs
    from gatekube.models.loader import get_embedder
    from gatekube.updates import wiring
    from gatekube.updates.kafka import KafkaConsumer, KafkaProducer
    from gatekube.updates.worker import Worker, run

    _log_setup()
    s = get_settings()
    port = s.metrics_port if metrics_port is None else metrics_port
    if port:
        obs.start_metrics_server(port)
    wiring.ensure(s)
    t = wiring.topics(s)
    producer = KafkaProducer(s.kafka_bootstrap, "gatekube-consumer")
    consumer = KafkaConsumer(s.kafka_bootstrap, s.kafka_group, t.main)
    worker = Worker(
        wiring.processor(s, _store(), get_embedder()),
        producer,
        t,
        max_attempts=s.update_max_attempts,
        backoff_seconds=s.update_backoff_seconds,
    )
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    def report_lag() -> None:
        while not stop.wait(15):
            try:
                for (topic, part), lag in consumer.lag().items():
                    obs.KAFKA_LAG.labels(topic=topic, partition=str(part)).set(lag)
            except Exception:  # noqa: BLE001, S110 - metrics must never stop the consumer
                pass

    threading.Thread(target=report_lag, daemon=True).start()
    try:
        stats = run(
            consumer,
            worker,
            producer,
            max_messages=max_messages,
            idle_polls=idle_exit,
            should_stop=stop.is_set,
        )
    finally:
        stop.set()
        consumer.close()
    typer.echo(json.dumps(stats))


@app.command("replay-dlq")
def replay_dlq_cmd(limit: int = typer.Option(None, help="Replay at most this many.")) -> None:
    """Move dead-lettered messages back to the main topic (fresh attempt count)."""
    from gatekube.updates import wiring
    from gatekube.updates.kafka import KafkaConsumer, KafkaProducer
    from gatekube.updates.worker import replay_dlq

    _log_setup()
    s = get_settings()
    wiring.ensure(s)
    t = wiring.topics(s)
    consumer = KafkaConsumer(s.kafka_bootstrap, s.kafka_group + "-dlq-replay", t.dlq)
    try:
        n = replay_dlq(consumer, KafkaProducer(s.kafka_bootstrap, "gatekube-replay"), t, limit)
    finally:
        consumer.close()
    typer.echo(f"replayed {n} message(s)")


@app.command("dlq-list")
def dlq_list(wait: int = typer.Option(10, help="Seconds of silence before stopping.")) -> None:
    """Print dead letters as JSON lines (reads with a throwaway group; commits nothing)."""
    import uuid

    from gatekube.updates import wiring
    from gatekube.updates.kafka import KafkaConsumer

    s = get_settings()
    wiring.ensure(s)
    c = KafkaConsumer(s.kafka_bootstrap, f"gatekube-peek-{uuid.uuid4().hex[:8]}", s.kafka_topic_dlq)
    idle = 0
    try:
        while idle < wait:
            rec = c.poll(1.0)
            if rec is None:
                idle += 1
                continue
            idle = 0
            typer.echo(
                json.dumps(
                    {
                        "key": rec.key,
                        "offset": rec.offset,
                        "headers": rec.headers,
                        "value": rec.value.decode(errors="replace")[:300],
                    }
                )
            )
    finally:
        c.close()


@app.command("send-update")
def send_update(
    version: str = typer.Option(...),
    page: str = typer.Option(..., help="Page path relative to content/en/docs."),
    to_commit: str = typer.Option(...),
    action: str = typer.Option("upsert"),
    content_sha: str = typer.Option(None, help="Default: the page's real blob id at to_commit."),
) -> None:
    """Publish one hand-made update message (demos and tests)."""
    from gatekube.ingest.sources import load_sources
    from gatekube.updates import wiring
    from gatekube.updates.kafka import KafkaProducer
    from gatekube.updates.messages import ATTEMPT, PageUpdate, git_blob_sha

    s = get_settings()
    src = load_sources(s.sources_file)[version]
    if content_sha is None:
        content_sha = (
            ""
            if action == "delete"
            else git_blob_sha(wiring.page_source(s, {version: src}).get(version, page, to_commit))
        )
    m = PageUpdate(version, page, src.commit, to_commit, action, content_sha, _now())
    wiring.ensure(s)
    p = KafkaProducer(s.kafka_bootstrap, "gatekube-cli")
    p.produce(s.kafka_topic_updates, m.key, m.to_bytes(), {ATTEMPT: "1"})
    p.flush()
    typer.echo(f"sent {m.key} id={m.message_id[:12]}")


@app.command("publish-raw")
def publish_raw(value: str, key: str = "poison") -> None:
    """Publish raw bytes to the updates topic (poison-message demo)."""
    from gatekube.updates import wiring
    from gatekube.updates.kafka import KafkaProducer

    s = get_settings()
    wiring.ensure(s)
    p = KafkaProducer(s.kafka_bootstrap, "gatekube-cli")
    p.produce(s.kafka_topic_updates, key, value.encode(), {})
    p.flush()
    typer.echo("sent")


@app.command("db-digest")
def db_digest(version: str = None, page: str = None) -> None:
    """Print row counts and a digest of section refs (to show a replay changed nothing)."""
    st = _store()
    where, params = [], []
    if version:
        where.append("version = %s")
        params.append(version)
    if page:
        where.append("page_path = %s")
        params.append(page)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    with st.conn.cursor() as cur:
        cur.execute(
            "SELECT count(*), coalesce(md5(string_agg(page_path || '#' || anchor || ':' || part "
            f"|| '=' || hash, ',' ORDER BY page_path, anchor, part)), '') FROM section_refs{w}",
            params,
        )
        refs, digest = cur.fetchone()
        cur.execute("SELECT count(*), count(embedding) FROM sections")
        texts, embedded = cur.fetchone()
        cur.execute("SELECT outcome, count(*) FROM processed_updates GROUP BY 1 ORDER BY 1")
        processed = dict(cur.fetchall())
    typer.echo(
        json.dumps(
            {
                "refs": refs,
                "digest": digest,
                "stored_texts": texts,
                "embedded_texts": embedded,
                "processed_updates": processed,
            }
        )
    )


if __name__ == "__main__":
    app()
