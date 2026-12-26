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
- Keyword search uses OR semantics: the question's English lexemes (stop words removed,
  stemmed) are each quoted and joined with `|`, ranked by `ts_rank_cd`. Quoting means no user
  input can break the query parser; empty queries return nothing.
- **Revised 2026-12-26 after the first eval run:** keyword search first used
  `websearch_to_tsquery`, which ANDs every word. Natural questions contain words no section
  has, so keyword hit@5 was 0.02 on the 50 questions
  (`eval/results/retrieval-2026-12-26-run1-and-keyword.md`). That was a method bug, not a
  property of keyword search, so it was fixed (with a regression test) before comparing modes.
- Vector search raises `hnsw.ef_search` to 200 so version filtering after the index scan still
  leaves enough candidates.

## Alternatives
- Weighted score sum: needs tuning per corpus.
- Rerank everything: CPU cost grows with corpus; 20 keeps latency bounded.

## Consequences
- Four comparable modes: keyword, vector, hybrid, hybrid_rerank. The eval measures each.
