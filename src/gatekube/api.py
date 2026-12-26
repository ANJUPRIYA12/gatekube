"""HTTP API. Phase 1: /healthz and /search."""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query

from gatekube.search.retrieve import MODES
from gatekube.settings import get_settings
from gatekube.types import Hit

SearchFn = Callable[[str, str, str], list[Hit]]


def _default_search_fn() -> SearchFn:
    from gatekube.db.store import Store
    from gatekube.models.loader import get_embedder, get_reranker
    from gatekube.search.retrieve import search

    s = get_settings()
    store = Store(s.database_url, dim=s.embed_dim)
    emb, rr = get_embedder(), get_reranker()

    def fn(query: str, version: str, mode: str) -> list[Hit]:
        return search(store, emb, rr, query, version, mode, s)

    return fn


def hit_json(h: Hit) -> dict:
    s = h.section
    return {
        "url": s.url,
        "page_path": s.page_path,
        "page_title": s.page_title,
        "heading_path": list(s.heading_path),
        "anchor": s.anchor,
        "part": s.part,
        "text": s.text,
        "score": round(h.score, 6),
        "source": h.source,
    }


def create_app(search_fn: SearchFn | None = None, load_models: bool = True) -> FastAPI:
    settings = get_settings()
    state: dict = {"search": search_fn}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if state["search"] is None and load_models:
            state["search"] = _default_search_fn()
        yield

    app = FastAPI(title="gatekube", lifespan=lifespan)
    app.state.gk = state
    from gatekube.observability import instrument

    instrument(app)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/search")
    def search(
        q: str = Query(..., max_length=2000),
        version: str = Query(...),
        mode: str = Query("hybrid_rerank"),
    ) -> dict:
        if version not in settings.versions:
            raise HTTPException(
                422, f"unknown version {version!r}; valid: {list(settings.versions)}"
            )
        if mode not in MODES:
            raise HTTPException(422, f"unknown mode {mode!r}; valid: {list(MODES)}")
        t0 = time.perf_counter()
        hits = state["search"](q, version, mode)
        return {
            "version": version,
            "mode": mode,
            "hits": [hit_json(h) for h in hits],
            "took_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    return app


app = create_app()  # uvicorn gatekube.api:app (models load at startup)
