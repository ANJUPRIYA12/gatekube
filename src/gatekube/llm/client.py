"""Compose the model client: cache + budget + queue around Groq, backup writer, recording,
tracing. `get_llm_client(settings)` is the only entry point the app and the eval use.

    Tracing( Recording?( Fallback( Managed( Groq | Fake | Recorded ) ) ) )
"""

from __future__ import annotations

import dataclasses
import logging

import psycopg

from gatekube.llm.types import (
    BudgetExhausted,
    LLMClient,
    LLMReply,
    LLMRequest,
    LLMUnavailable,
    RateLimited,
)
from gatekube.observability import observe_llm_call
from gatekube.settings import Settings

log = logging.getLogger(__name__)
MODES = ("auto", "groq", "fake", "recorded")


class ManagedClient:
    """Cache first (free); otherwise spend one unit of the daily (model, purpose) budget,
    then call. The budget is spent before the call so a crash can't under-count."""

    def __init__(self, inner: LLMClient, ledger, cache):
        self.inner, self.ledger, self.cache = inner, ledger, cache
        self.source = inner.source

    def complete(self, req: LLMRequest) -> LLMReply:
        key = req.cache_key()
        hit = self.cache.get(key)
        if hit is not None:
            observe_llm_call(req.model, req.purpose, "cache")
            return hit
        self.ledger.consume(req.model, req.purpose)
        reply = self.inner.complete(req)
        observe_llm_call(
            req.model, req.purpose, reply.source, reply.prompt_tokens, reply.completion_tokens
        )
        if reply.text:
            self.cache.put(key, reply)
        return reply


class FallbackClient:
    """If the writer is rate-limited, unavailable or out of budget, ask the backup writer."""

    FALLBACK_ON = (RateLimited, LLMUnavailable, BudgetExhausted)

    def __init__(self, inner: LLMClient, primary: str, backup: str, backup_effort: str | None):
        self.inner, self.primary, self.backup = inner, primary, backup
        self.backup_effort = backup_effort
        self.source = inner.source

    def complete(self, req: LLMRequest) -> LLMReply:
        try:
            return self.inner.complete(req)
        except self.FALLBACK_ON as e:
            if req.model != self.primary or not self.backup or self.backup == self.primary:
                raise
            log.warning(
                "writer %s failed (%s); using backup %s", req.model, type(e).__name__, self.backup
            )
        return self.inner.complete(
            dataclasses.replace(req, model=self.backup, reasoning_effort=self.backup_effort)
        )


def _resolve_mode(s: Settings) -> str:
    mode = (s.llm_mode or "auto").lower()
    if mode not in MODES:
        raise ValueError(f"LLM_MODE must be one of {MODES}, got {mode!r}")
    if mode == "auto":
        return "groq" if s.groq_api_key is not None else "fake"
    return mode


def get_llm_client(s: Settings, conn=None) -> LLMClient:
    """conn: a psycopg connection for the persistent budget ledger and reply cache. Without
    it (unit tests, scripts) both live in memory and reset with the process."""
    from gatekube.llm.fake import FakeLLMClient
    from gatekube.llm.recorded import RecordedLLMClient, RecordingClient
    from gatekube.llm.tracing import maybe_trace

    mode = _resolve_mode(s)
    client: LLMClient
    if mode == "fake":
        client = FakeLLMClient()
    elif mode == "recorded":
        client = RecordedLLMClient(s.llm_record_path)
    else:
        if s.groq_api_key is None:
            raise ValueError("LLM_MODE=groq needs GROQ_API_KEY in .env")
        from gatekube.llm.groq import GroqClient
        from gatekube.llm.ledger import (
            MemoryBudgetLedger,
            MemoryReplyCache,
            PgBudgetLedger,
            PgReplyCache,
            migrate_llm,
        )
        from gatekube.llm.limiter import RateLimiter

        limiter = RateLimiter(
            s.llm_requests_per_minute, s.llm_tokens_per_minute, max_wait_s=s.llm_max_wait_s
        )
        raw = GroqClient(
            s.groq_api_key,
            base_url=s.groq_base_url,
            timeout_s=s.llm_timeout_s,
            max_retries=s.llm_max_retries,
            max_wait_s=s.llm_max_wait_s,
            limiter=limiter,
        )
        limits = {"demo": s.llm_daily_budget_demo, "tests": s.llm_daily_budget_tests}
        if conn is not None:
            try:
                migrate_llm(conn)
            except psycopg.OperationalError:
                # Don't crash start-up when the DB is down; `gatekube index` (the deploy job)
                # also creates these tables, and requests return 503 until the DB is back.
                log.warning("database unavailable at start-up; LLM tables not checked")
            ledger, cache = PgBudgetLedger(conn, limits), PgReplyCache(conn)
        else:
            log.warning("no database connection: LLM budget and cache are in memory only")
            ledger, cache = MemoryBudgetLedger(limits), MemoryReplyCache()
        client = ManagedClient(raw, ledger, cache)

    client = FallbackClient(
        client, s.writer_model, s.backup_writer_model, s.backup_reasoning_effort
    )
    if s.llm_record and mode != "recorded":
        client = RecordingClient(client, s.llm_record_path)
    return maybe_trace(client, s)
