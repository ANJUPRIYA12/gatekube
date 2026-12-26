# 0004 — Content-addressed sections

**Status:** accepted, 2026-12-26

## Context
Three versions of the docs share most of their text. Embedding is the slowest step, and in
phase 4 updates arrive page by page and may be delivered twice.

## Decision
- Each section's identity is `sha256` of its text with whitespace collapsed (`fingerprint`).
- `sections(hash PK, text, embedding, tsv)` stores each distinct text once.
- `section_refs(version, page_path, anchor, part → hash)` says where that text appears in each
  version.
- `sync_version` makes the refs for one version equal to a new list of sections, in one
  transaction, and only inserts texts whose hash is new. Embedding runs only for rows where
  `embedding IS NULL`. `prune_orphans` removes texts no version uses any more.

## Alternatives
- One row per (version, section): simple, but triples storage and embedding work.
- Diff by file modification time: breaks on rebases and doesn't detect identical text.

## Consequences
- "Skip unchanged sections" and "store shared text once" come from the same mechanism.
- Re-running an index or replaying an update message changes nothing (idempotent) — the base
  of the phase 4 Kafka consumer.
- The heading path is part of the hashed text, so a renamed heading counts as a change.
