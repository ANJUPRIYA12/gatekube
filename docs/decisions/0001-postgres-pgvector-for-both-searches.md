# 0001 — One Postgres for keyword and meaning search

**Status:** accepted, 2026-12-26

## Context
We need keyword search and vector (meaning) search, both filtered by docs version, on free
hosting. Neon's free plan offers Postgres with the pgvector extension.

## Decision
Use Postgres 17 + pgvector for both: built-in full-text search (`tsvector`, `websearch_to_tsquery`,
`ts_rank_cd`) for keywords, pgvector HNSW cosine index for meaning. Local dev uses the
`pgvector/pgvector:pg17` image (checked working under a 512 MB limit on 2026-12-26).

## Alternatives
- Elasticsearch/OpenSearch + a vector DB: better BM25, but two more systems to run and no free host.
- Qdrant/Weaviate: good vector search, still needs a separate keyword engine.
- ParadeDB `pg_search` (real BM25 in Postgres): not available on every free host; revisit if
  keyword quality is the bottleneck.

## Consequences
- Version filter is a plain `WHERE version = $1` join, so leaks across versions are easy to test.
- Postgres `ts_rank_cd` is not true BM25; the retrieval eval measures whether that matters.
