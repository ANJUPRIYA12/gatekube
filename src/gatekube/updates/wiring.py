"""Build poller / consumer objects from Settings (used by the CLI)."""

from __future__ import annotations

from pathlib import Path

from gatekube.ingest.corpus import page_filter, select_versions
from gatekube.ingest.sources import load_sources
from gatekube.settings import Settings
from gatekube.updates.worker import Topics


def topics(s: Settings) -> Topics:
    return Topics(main=s.kafka_topic_updates, dlq=s.kafka_topic_dlq)


def ensure(s: Settings) -> None:
    from gatekube.updates.kafka import ensure_topics

    ensure_topics(
        s.kafka_bootstrap, {s.kafka_topic_updates: s.kafka_partitions, s.kafka_topic_dlq: 1}
    )


def page_source(s: Settings, sources):
    from gatekube.updates.pages import GitPageSource, HttpPageSource

    if s.update_page_source == "http":
        return HttpPageSource(s.raw_base_url)
    if s.update_page_source == "git":
        return GitPageSource(Path(s.data_dir), sources)
    raise ValueError(f"UPDATE_PAGE_SOURCE must be git or http, not {s.update_page_source!r}")


def processor(s: Settings, store, embedder):
    from gatekube.updates.pages import context_loader
    from gatekube.updates.processor import UpdateProcessor

    sources = load_sources(s.sources_file)
    versions = select_versions(sources, s.index_versions)
    return UpdateProcessor(
        store,
        embedder,
        page_source(s, sources),
        context_for=context_loader(Path(s.data_dir), sources),
        versions=versions,
        page_filter=page_filter(s.index_page_globs),
    )
