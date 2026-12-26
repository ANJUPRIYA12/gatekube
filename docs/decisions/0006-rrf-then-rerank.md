# 0006 — Merge with Reciprocal Rank Fusion, then rerank 20

**Status:** accepted, 2026-12-26

## Context
Keyword scores (`ts_rank_cd`) and cosine similarities are on different scales, so adding them
needs tuning we have no data for.

## Decision
- Keyword top 20 and vector top 20 (both filtered by version) are merged with RRF:
  `score = Σ 1/(60 + rank)`. Only ranks matter, so no calibration.
- The cross-encoder reranks the top 20 merged sections and the best 5 are returned.
- Results are deduplicated by (page, anchor): windows of one section count once, because a
  citation points to an anchor.
- Keyword search uses `websearch_to_tsquery`, which never raises on user input
  (quotes, `-`, `|`, `!`); empty queries return nothing.
- Vector search raises `hnsw.ef_search` to 200 so version filtering after the index scan still
  leaves enough candidates.

## Alternatives
- Weighted score sum: needs tuning per corpus.
- Rerank everything: CPU cost grows with corpus; 20 keeps latency bounded.

## Consequences
- Four comparable modes: keyword, vector, hybrid, hybrid_rerank. The eval measures each.
