"""Find docs pages that changed on each version's branch and publish one message per page."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from gatekube.ingest.sources import DOCS_PREFIX, SECTIONS, Source, in_scope
from gatekube.updates.bus import Producer
from gatekube.updates.messages import ATTEMPT, PageUpdate
from gatekube.updates.pages import object_repo

log = logging.getLogger(__name__)


@dataclass(frozen=True, order=True)
class Change:
    status: str  # git status letter: A M D T
    page_path: str  # relative to content/en/docs
    blob: str  # blob id at the new commit; zeros for D


class GitOps(Protocol):
    def head(self, src: Source) -> str: ...

    def changed_pages(self, src: Source, from_commit: str, to_commit: str) -> list[Change]: ...


class PollerState(Protocol):
    def poller_head(self, version: str) -> str | None: ...

    def set_poller_head(self, version: str, commit: str) -> None: ...


def parse_raw_diff(z: str) -> list[Change]:
    """Parse `git diff --raw --no-renames --no-abbrev -z` (meta NUL path NUL ...)."""
    parts = z.split("\0")
    out: list[Change] = []
    for i in range(0, len(parts) - 1, 2):
        meta, path = parts[i], parts[i + 1]
        if not meta.startswith(":"):
            continue
        _old_mode, _new_mode, _old, new, status = meta[1:].split()
        if in_scope(path):
            out.append(Change(status[0], path[len(DOCS_PREFIX) :], new))
    return out


class GitCli:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    def _repo(self, src: Source):
        return object_repo(self.data_dir, src.repo)

    def head(self, src: Source) -> str:
        repo = self._repo(src)
        repo.ensure()
        return repo.ls_remote_head(src.branch)

    def changed_pages(self, src: Source, from_commit: str, to_commit: str) -> list[Change]:
        paths = [f"{DOCS_PREFIX}{s}" for s in SECTIONS]
        return parse_raw_diff(self._repo(src).diff_raw(from_commit, to_commit, *paths))


def poll(
    sources: dict[str, Source],
    git: GitOps,
    state: PollerState,
    producer: Producer,
    topic: str,
    now: str,
    versions: Iterable[str] | None = None,
    since: str | None = None,
    to: str | None = None,
    save_state: bool = True,
    page_filter: Callable[[str], bool] | None = None,
) -> list[PageUpdate]:
    """Publish one message per changed in-scope page; then remember the new head.

    State is saved only after the broker acknowledged every message, so a crash re-sends
    (harmless: same message_id) rather than loses updates.
    """
    chosen = list(versions) if versions else list(sources)
    for v in chosen:
        if v not in sources:
            raise ValueError(f"unknown version {v!r}; known: {list(sources)}")
    if to is not None or since is not None:
        save_state = save_state and to is None
    keep = page_filter or (lambda _p: True)

    sent: list[PageUpdate] = []
    for v in chosen:
        src = sources[v]
        head = to or git.head(src)
        start = since or state.poller_head(v) or src.commit
        if start == head:
            log.info("%s: no new commits (%s)", v, head[:12])
            continue
        msgs = []
        for ch in git.changed_pages(src, start, head):
            if not keep(ch.page_path):
                continue
            delete = ch.status == "D"
            msgs.append(
                PageUpdate(
                    version=v,
                    page_path=ch.page_path,
                    from_commit=start,
                    to_commit=head,
                    action="delete" if delete else "upsert",
                    content_sha="" if delete else ch.blob,
                    polled_at=now,
                )
            )
        for m in msgs:
            producer.produce(topic, m.key, m.to_bytes(), {ATTEMPT: "1"})
        producer.flush()
        if save_state:
            state.set_poller_head(v, head)
        log.info("%s: %s..%s -> %d message(s)", v, start[:12], head[:12], len(msgs))
        sent.extend(msgs)
    return sent
