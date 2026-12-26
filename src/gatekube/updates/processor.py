"""Apply one page-update message to the index. Safe to run any number of times."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Protocol

from gatekube.ingest.chunk import VersionContext, chunk_page
from gatekube.ingest.indexer import embed_missing
from gatekube.models.encoders import Embedder
from gatekube.updates.messages import PageUpdate, PermanentError, git_blob_sha, parse_time

# Outcomes (also the `result` label of kafka_messages_total)
APPLIED, DUPLICATE, STALE, SKIPPED = "applied", "duplicate", "stale", "skipped"


class ContentMismatch(RuntimeError):
    """The fetched page is not the content the poller saw (wrong commit or corrupted)."""


class PageSource(Protocol):
    def get(self, version: str, page_path: str, commit: str) -> bytes: ...


class UpdateProcessor:
    def __init__(
        self,
        store,
        embedder: Embedder,
        pages: PageSource,
        context_for: Callable[[str], VersionContext],
        versions: Iterable[str],
        page_filter: Callable[[str], bool] | None = None,
    ):
        self.store, self.embedder, self.pages = store, embedder, pages
        self.context_for = context_for
        self.versions = set(versions)
        self.page_filter = page_filter or (lambda _p: True)

    def process(self, msg: PageUpdate) -> str:
        if msg.version not in self.versions:
            raise PermanentError(f"version {msg.version} is not indexed here")
        st = self.store
        if st.is_processed(msg.message_id):
            # A crash after commit but before embedding is healed here.
            embed_missing(st, self.embedder)
            return DUPLICATE
        if not self.page_filter(msg.page_path):
            st.mark_processed(msg.message_id, msg.version, msg.page_path, msg.content_sha, SKIPPED)
            return SKIPPED

        # Network and CPU work happen before the transaction, so it stays short.
        sections = []
        if msg.action == "upsert":
            content = self.pages.get(msg.version, msg.page_path, msg.to_commit)
            if git_blob_sha(content) != msg.content_sha:
                raise ContentMismatch(f"{msg.page_path}@{msg.to_commit[:12]}: content sha differs")
            sections = chunk_page(
                content.decode("utf-8"), self.context_for(msg.version), msg.page_path
            )

        polled = parse_time(msg.polled_at)
        with st.transaction():
            st.lock_page(msg.version, msg.page_path)  # serialise consumers on one page
            if st.is_processed(msg.message_id):
                outcome = DUPLICATE
            else:
                last = st.page_state(msg.version, msg.page_path)
                if last is not None and last > polled:
                    outcome = STALE  # a newer poll already set this page
                else:
                    st.replace_page(msg.version, msg.page_path, sections)
                    st.set_page_state(msg.version, msg.page_path, msg.to_commit, polled)
                    st.prune_orphans()
                    outcome = APPLIED
                st.mark_processed(
                    msg.message_id, msg.version, msg.page_path, msg.content_sha, outcome
                )
        embed_missing(st, self.embedder)
        return outcome
