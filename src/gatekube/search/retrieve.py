"""Four search modes over one docs version: keyword, vector, hybrid (RRF), hybrid + rerank."""

from __future__ import annotations

from typing import Literal

import numpy as np

from gatekube.db.store import Store
from gatekube.models.encoders import Embedder, Reranker
from gatekube.observability import search_timer
from gatekube.settings import Settings
from gatekube.types import Hit

Mode = Literal["keyword", "vector", "hybrid", "hybrid_rerank"]
MODES: tuple[str, ...] = ("keyword", "vector", "hybrid", "hybrid_rerank")
MAX_QUERY_CHARS = 1000


# Keyword query with OR semantics: the question's English lexemes (stop words removed,
# stemmed by to_tsvector), each quoted so no character can break to_tsquery, joined by "|".
# ts_rank_cd then ranks sections containing more / closer query terms higher.
# (websearch_to_tsquery ANDs every word, so natural questions matched almost nothing.)
OR_TSQUERY = (
    "SELECT to_tsquery('english', string_agg(quote_literal(lex), ' | ')) AS q "
    "FROM unnest(tsvector_to_array(to_tsvector('english', %s))) AS lex"
)


class UnknownVersion(ValueError):
    pass


def _dedupe(hits: list[Hit], k: int) -> list[Hit]:
    """Keep the best-ranked part of each (page, anchor); citations point at anchors."""
    seen, out = set(), []
    for h in hits:
        if h.section.ref in seen:
            continue
        seen.add(h.section.ref)
        out.append(h)
        if len(out) == k:
            break
    return out


def keyword(store: Store, query: str, version: str, k: int) -> list[Hit]:
    q = query[:MAX_QUERY_CHARS]
    with store.conn.cursor() as cur:
        cur.execute(
            f"SELECT {store._COLS}, ts_rank_cd(s.tsv, t.q) AS rank "
            "FROM section_refs r JOIN sections s USING (hash), "
            f"({OR_TSQUERY}) t "
            "WHERE r.version = %s AND t.q IS NOT NULL AND s.tsv @@ t.q "
            "ORDER BY rank DESC, r.page_path, r.anchor, r.part LIMIT %s",
            (q, version, k * 3),
        )
        rows = cur.fetchall()
    return _dedupe([Hit(store.row_to_section(r), float(r[8]), "keyword") for r in rows], k)


def vector(store: Store, embedder: Embedder, query: str, version: str, k: int) -> list[Hit]:
    qv = np.asarray(embedder.embed_query(query[:MAX_QUERY_CHARS]), dtype=np.float32)
    with store.conn.transaction(), store.conn.cursor() as cur:
        cur.execute("SET LOCAL hnsw.ef_search = 200")
        cur.execute(
            f"SELECT {store._COLS}, 1 - (s.embedding <=> %s) AS sim "
            "FROM section_refs r JOIN sections s USING (hash) "
            "WHERE r.version = %s AND s.embedding IS NOT NULL "
            "ORDER BY s.embedding <=> %s, r.page_path, r.anchor, r.part LIMIT %s",
            (qv, version, qv, k * 3),
        )
        rows = cur.fetchall()
    return _dedupe([Hit(store.row_to_section(r), float(r[8]), "vector") for r in rows], k)


def rrf(lists: list[list[Hit]], k: int = 60) -> list[Hit]:
    """Reciprocal Rank Fusion: score = sum over lists of 1 / (k + rank)."""
    scores: dict[tuple, float] = {}
    first: dict[tuple, Hit] = {}
    order: dict[tuple, int] = {}
    for hits in lists:
        for rank, h in enumerate(hits, start=1):
            key = h.section.ref
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
            if key not in first:
                first[key] = h
                order[key] = len(order)
    keys = sorted(scores, key=lambda x: (-scores[x], order[x]))
    return [Hit(first[x].section, scores[x], "hybrid") for x in keys]


def rerank(reranker: Reranker, query: str, hits: list[Hit], n: int) -> list[Hit]:
    if not hits:
        return []
    scores = reranker.score(query[:MAX_QUERY_CHARS], [h.section.text for h in hits])
    ranked = sorted(zip(hits, scores, strict=True), key=lambda p: -p[1])
    return [Hit(h.section, float(s), "rerank") for h, s in ranked[:n]]


def search(
    store: Store,
    embedder: Embedder,
    reranker: Reranker,
    query: str,
    version: str,
    mode: str,
    settings: Settings,
    top_n: int | None = None,
) -> list[Hit]:
    if version not in settings.versions:
        raise UnknownVersion(f"unknown version {version!r}; valid: {list(settings.versions)}")
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; valid: {list(MODES)}")
    n = top_n or settings.top_n
    if not query or not query.strip():
        return []
    with search_timer(mode):
        return _search(store, embedder, reranker, query, version, mode, settings, n)


def _search(store, embedder, reranker, query, version, mode, settings, n) -> list[Hit]:
    if mode == "keyword":
        return keyword(store, query, version, n)
    if mode == "vector":
        return vector(store, embedder, query, version, n)
    merged = rrf(
        [
            keyword(store, query, version, settings.keyword_k),
            vector(store, embedder, query, version, settings.vector_k),
        ],
        k=settings.rrf_k,
    )
    if mode == "hybrid":
        return merged[:n]
    return rerank(reranker, query, merged[: settings.rerank_candidates], n)
