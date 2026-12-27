"""The page-update message: one Kafka message per changed docs page.

`message_id` hashes only what decides the result of processing (version, page, target commit,
action, content), so the same change seen twice -- by two polls, a retry, or a DLQ replay --
has the same id and is applied at most once.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from gatekube.ingest.sources import SECTIONS

ACTIONS = ("upsert", "delete")
# Kafka header names
ATTEMPT = "attempt"  # 1 for the first delivery, +1 per retry
NOT_BEFORE = "not-before"  # unix seconds; retry back-off
ERROR = "error"  # last error (DLQ and retries)

_SHA1 = re.compile(r"^[0-9a-f]{40}$")
_VERSION = re.compile(r"^v\d+\.\d+$")
_PAGE = re.compile(r"^[A-Za-z0-9_.\-/]+\.md$")
_FIELDS = ("version", "page_path", "from_commit", "to_commit", "action", "content_sha", "polled_at")


class PermanentError(Exception):
    """Processing can never succeed; retrying is pointless (goes straight to the DLQ)."""


class InvalidMessage(PermanentError):
    pass


def git_blob_sha(content: bytes) -> str:
    """The id git gives a file's content (`git hash-object`)."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()  # noqa: S324


def parse_time(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass(frozen=True)
class PageUpdate:
    version: str  # "v1.38"
    page_path: str  # relative to content/en/docs, like Section.page_path
    from_commit: str
    to_commit: str
    action: str  # "upsert" | "delete"
    content_sha: str  # git blob id of the page at to_commit; "" for delete
    polled_at: str  # ISO-8601 UTC; orders messages for the same page (stale guard)

    def __post_init__(self) -> None:
        if not _VERSION.match(self.version):
            raise InvalidMessage(f"bad version {self.version!r}")
        p = self.page_path
        if (
            not _PAGE.match(p)
            or ".." in p.split("/")
            or p.split("/", 1)[0] not in SECTIONS
            or "/" not in p
        ):
            raise InvalidMessage(f"page_path out of scope: {p!r}")
        for name in ("from_commit", "to_commit"):
            if not _SHA1.match(getattr(self, name)):
                raise InvalidMessage(f"{name} must be 40 hex chars")
        if self.action not in ACTIONS:
            raise InvalidMessage(f"bad action {self.action!r}")
        if self.action == "delete" and self.content_sha != "":
            raise InvalidMessage("delete must have empty content_sha")
        if self.action == "upsert" and not _SHA1.match(self.content_sha):
            raise InvalidMessage("upsert needs content_sha (40 hex chars)")
        try:
            parse_time(self.polled_at)
        except (TypeError, ValueError) as e:
            raise InvalidMessage(f"bad polled_at {self.polled_at!r}") from e

    @property
    def message_id(self) -> str:
        raw = "|".join(
            (self.version, self.page_path, self.to_commit, self.action, self.content_sha)
        )
        return hashlib.sha256(raw.encode()).hexdigest()

    @property
    def key(self) -> str:
        """Kafka key: all updates of one page go to one partition, in order."""
        return f"{self.version}:{self.page_path}"

    def to_bytes(self) -> bytes:
        return json.dumps({"message_id": self.message_id, **asdict(self)}, sort_keys=True).encode()

    @classmethod
    def from_bytes(cls, raw: bytes) -> PageUpdate:
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as e:
            raise InvalidMessage("not JSON") from e
        if not isinstance(data, dict):
            raise InvalidMessage("not a JSON object")
        missing = [f for f in _FIELDS if not isinstance(data.get(f), str)]
        if missing:
            raise InvalidMessage(f"missing or non-string fields: {missing}")
        msg = cls(**{f: data[f] for f in _FIELDS})
        if "message_id" in data and data["message_id"] != msg.message_id:
            raise InvalidMessage("message_id does not match content")
        return msg
