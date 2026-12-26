"""Replay saved replies (phase 6 load tests and rollback demos) and record them.

A recording is JSONL, one reply per line, keyed by LLMRequest.cache_key(). Prompts are not
stored, only replies and token counts. Replayed replies have source="recorded" and every
report built from them must say so.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path

from gatekube.llm.types import LLMClient, LLMReply, LLMRequest, RecordingMissing


class RecordedLLMClient:
    source = "recorded"

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._replies: dict[str, dict] = {}
        with self.path.open() as f:  # FileNotFoundError if absent: fail loudly
            for line in f:
                if line.strip():
                    row = json.loads(line)
                    self._replies[row["key"]] = row["reply"]

    def __len__(self) -> int:
        return len(self._replies)

    def complete(self, req: LLMRequest) -> LLMReply:
        r = self._replies.get(req.cache_key())
        if r is None:
            raise RecordingMissing(f"no recorded reply for this {req.model} request")
        return LLMReply(
            text=r["text"],
            prompt_tokens=int(r["prompt_tokens"]),
            completion_tokens=int(r["completion_tokens"]),
            model=r["model"],
            cached=False,
            source="recorded",
        )


class RecordingClient:
    """Wraps a real client and appends every reply it returns."""

    def __init__(self, inner: LLMClient, path: str | Path):
        self.inner, self.path = inner, Path(path)
        self.source = inner.source
        self._lock = threading.Lock()

    def complete(self, req: LLMRequest) -> LLMReply:
        reply = self.inner.complete(req)
        row = {
            "key": req.cache_key(),
            "model": req.model,
            "source": reply.source,
            "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "reply": reply.to_json(),
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return reply
