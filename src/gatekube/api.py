"""HTTP API: /healthz, /search (phase 1) and POST /ask (phase 2)."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager, contextmanager

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from gatekube.observability import observe_answer
from gatekube.search.retrieve import MODES
from gatekube.settings import Settings, get_settings
from gatekube.types import Hit, hit_json

log = logging.getLogger(__name__)

SearchFn = Callable[[str, str, str], list[Hit]]
AskFn = Callable[[str, str], dict]

__all__ = ["AskFn", "SearchFn", "create_app", "hit_json"]


def _default_fns(s: Settings) -> tuple[SearchFn, AskFn, Callable[[], None]]:
    import psycopg

    from gatekube.db.connection import ThreadLocalConnection
    from gatekube.db.store import Store
    from gatekube.models.loader import get_embedder, get_reranker
    from gatekube.search.retrieve import search

    store = Store(s.database_url, dim=s.embed_dim)
    emb, rr = get_embedder(), get_reranker()

    def search_fn(query: str, version: str, mode: str) -> list[Hit]:
        return search(store, emb, rr, query, version, mode, s)

    def pool_search(query: str, version: str, top_n: int, candidates: int) -> list[Hit]:
        wide = s.model_copy(
            update={
                "keyword_k": max(s.keyword_k, candidates),
                "vector_k": max(s.vector_k, candidates),
                "rerank_candidates": candidates,
            }
        )
        return search(store, emb, rr, query, version, "hybrid_rerank", wide, top_n=top_n)

    # A separate connection for the LLM budget/cache so it never waits on a search.
    # One connection per thread: the API runs handlers in a thread pool.
    llm_conn = ThreadLocalConnection(lambda: psycopg.connect(s.database_url, autocommit=True))
    ask_fn = _make_ask_fn(s, llm_conn, pool_search)

    def ready_fn() -> None:
        store.conn.execute("SELECT 1")

    return search_fn, ask_fn, ready_fn


def _make_ask_fn(s: Settings, conn, pool_search) -> AskFn:
    from gatekube.answer.graph import Answerer
    from gatekube.llm.client import get_llm_client

    try:
        llm = get_llm_client(s, conn=conn)
    except FileNotFoundError:
        # LLM_MODE=recorded with no recordings yet: keep /search up, make /ask say why.
        log.error("LLM recordings file %s not found; /ask is disabled", s.llm_record_path)

        def disabled(question: str, version: str) -> dict:
            raise RuntimeError(f"LLM recordings file {s.llm_record_path} not found")

        return disabled
    answerer = Answerer(s, llm, pool_search)

    def ask_fn(question: str, version: str) -> dict:
        return answerer.ask(question, version, purpose="demo")

    return ask_fn


class AskBody(BaseModel):
    question: str
    version: str


def _error_body(version: str, t0: float) -> dict:
    return {
        "status": "error",
        "version": version,
        "answer": None,
        "citations": [],
        "closest_sections": [],
        "attempts": 0,
        "check": {"passed": False, "problems": [{"kind": "error", "detail": "internal error"}]},
        "usage": {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cached": False},
        "models": {},
        "llm": None,
        "took_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


def create_app(
    search_fn: SearchFn | None = None,
    load_models: bool = True,
    answer_fn: AskFn | None = None,
    ready_fn: Callable[[], None] | None = None,
) -> FastAPI:
    settings = get_settings()
    state: dict = {"search": search_fn, "ask": answer_fn, "ready": ready_fn}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if load_models and (state["search"] is None or state["ask"] is None):
            default_search, default_ask, default_ready = _default_fns(settings)
            state["search"] = state["search"] or default_search
            state["ask"] = state["ask"] or default_ask
            state["ready"] = state["ready"] or default_ready
        yield

    app = FastAPI(title="gatekube", lifespan=lifespan)
    app.state.gk = state
    # Bounds parallel search/LLM work (and so DB connections and memory); extra requests wait.
    slots = threading.BoundedSemaphore(settings.max_concurrent_requests)

    @contextmanager
    def work_slot():
        if not slots.acquire(timeout=settings.queue_timeout_s):
            raise HTTPException(503, "busy: too many requests in progress, retry shortly")
        try:
            yield
        finally:
            slots.release()

    def _check_version(version: str) -> None:
        if version not in settings.versions:
            raise HTTPException(
                422, f"unknown version {version!r}; valid: {list(settings.versions)}"
            )

    from gatekube.observability import instrument

    instrument(app)

    @app.exception_handler(psycopg.OperationalError)
    async def db_down(request, exc):  # noqa: ARG001
        log.warning("database unavailable: %s", type(exc).__name__)
        return JSONResponse({"detail": "database unavailable, retry shortly"}, status_code=503)

    @app.exception_handler(psycopg.errors.UndefinedTable)
    async def no_index(request, exc):  # noqa: ARG001
        log.warning("index tables missing: run `gatekube index`")
        return JSONResponse({"detail": "index not built yet, retry later"}, status_code=503)

    @app.get("/readyz")
    def readyz() -> dict:
        """Readiness: the database answers. /healthz is liveness only (process is up)."""
        try:
            if state["ready"] is not None:
                state["ready"]()
        except psycopg.OperationalError as exc:
            raise HTTPException(503, "database unavailable") from exc
        return {"status": "ready"}

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/search")
    def search(
        q: str = Query(..., max_length=2000),
        version: str = Query(...),
        mode: str = Query("hybrid_rerank"),
    ) -> dict:
        _check_version(version)
        if mode not in MODES:
            raise HTTPException(422, f"unknown mode {mode!r}; valid: {list(MODES)}")
        t0 = time.perf_counter()
        with work_slot():
            hits = state["search"](q, version, mode)
        return {
            "version": version,
            "mode": mode,
            "hits": [hit_json(h) for h in hits],
            "took_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    @app.post("/ask")
    def ask(body: AskBody) -> dict:
        _check_version(body.version)
        q = body.question.strip()
        if not q:
            raise HTTPException(422, "question is empty")
        if len(body.question) > settings.max_question_chars:
            raise HTTPException(422, f"question longer than {settings.max_question_chars} chars")
        t0 = time.perf_counter()
        with work_slot():  # outside the try: a busy 503 must not become an "error" body
            try:
                result = state["ask"](q, body.version)
            except Exception:
                log.exception("POST /ask failed")
                result = _error_body(body.version, t0)
        observe_answer(result.get("status") or "error")
        return result

    return app


app = create_app()  # uvicorn gatekube.api:app (models load at startup)
