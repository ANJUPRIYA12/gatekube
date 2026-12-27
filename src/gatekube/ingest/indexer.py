"""Fetch -> split -> sync -> embed, for all configured versions."""

from __future__ import annotations

import time
from dataclasses import asdict
from pathlib import Path

from gatekube.db.store import Store
from gatekube.ingest.corpus import page_filter, select_versions, version_sections
from gatekube.ingest.sources import load_sources
from gatekube.models.encoders import Embedder


def embed_missing(store: Store, embedder: Embedder, batch: int = 256) -> int:
    done = 0
    while True:
        rows = store.hashes_missing_embeddings(limit=batch)
        if not rows:
            return done
        vecs = embedder.embed_docs([t for _, t in rows])
        store.set_embeddings([(h, v) for (h, _), v in zip(rows, vecs, strict=True)])
        done += len(rows)


def build_index(
    store: Store,
    embedder: Embedder,
    data_dir: Path,
    sources_file: str,
    versions: tuple[str, ...] = (),
    page_globs: tuple[str, ...] = (),
) -> dict:
    """Index all versions, or only `versions` / pages matching `page_globs` (CI subset)."""
    report: dict = {"versions": {}}
    if page_globs:
        report["page_globs"] = list(page_globs)
    keep = page_filter(page_globs)
    sources = load_sources(sources_file)
    t0 = time.perf_counter()
    for version in select_versions(sources, versions):
        src = sources[version]
        vdir = data_dir / version
        secs = version_sections(vdir, version, keep)
        stats = store.sync_version(version, secs)
        report["versions"][version] = {
            "commit": src.commit,
            "sections": len(secs),
            "pages": len({s.page_path for s in secs}),
            **asdict(stats),
        }
    report["orphans_pruned"] = store.prune_orphans()
    t1 = time.perf_counter()
    report["embedded_now"] = embed_missing(store, embedder)
    t2 = time.perf_counter()
    report["sync_seconds"] = round(t1 - t0, 2)
    report["embed_seconds"] = round(t2 - t1, 2)
    report["totals"] = store.counts()
    total_refs = sum(v["refs"] for v in report["totals"]["per_version"].values())
    report["stored_texts_vs_refs"] = f"{report['totals']['stored_texts']} / {total_refs}"
    return report
