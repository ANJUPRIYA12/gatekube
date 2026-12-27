# 0030 — Kafka page-update message and idempotency

**Status:** accepted, 2026-12-27

## Context
The brief: "a poller sends one Kafka message per changed page. Processing a message twice
changes nothing." Kafka delivers at least once: a consumer crash after applying a message but
before committing its offset redelivers it, and the poller may publish the same change twice.

## Decision
- **One message per changed page**, JSON, key = `version:page_path` so every update of a page
  lands on one partition, in order. Fields: `version, page_path, from_commit, to_commit,
  action (upsert|delete), content_sha (git blob id at to_commit, "" for delete), polled_at`.
- **`message_id = sha256(version|page_path|to_commit|action|content_sha)`** — only what decides
  the result. `from_commit` and `polled_at` are left out, so two polls that see the same change
  produce the same id. A received `message_id` that does not match the content is rejected.
- **Consumer = idempotent handler + manual commits.** Skip if `message_id` is in
  `processed_updates`; otherwise fetch the page at `to_commit`, check its git blob id equals
  `content_sha`, chunk it, and in **one transaction** (with a per-page advisory lock):
  `replace_page` (content-addressed, so unchanged sections are no-ops), update `page_state`,
  prune orphan texts, insert `processed_updates`. Embedding of new texts runs after the commit
  and is re-run on duplicates, so a crash between the two heals itself.
- **Stale guard:** `page_state.polled_at` per page. A retried message from an older poll that
  arrives after a newer one is recorded as `stale` and not applied.
- Offsets are committed only after the outcome is durable (applied, retry re-published, or
  dead-lettered). At-least-once delivery + idempotent handler = effectively once.

## Alternatives
- Kafka exactly-once transactions: only cover Kafka→Kafka; the side effect is in Postgres.
- Using the Kafka offset as the dedup key: a re-published duplicate has a new offset.
- Comparing commit ancestry for ordering: needs history in the consumer; poll time is enough.

## Consequences
- Proven by tests: unit (in-memory bus + fake store) and integration (real Postgres, and real
  Kafka 4.4.0) — after a replay, `sections`, `section_refs`, `processed_updates` and
  `page_state` are byte-identical.
- `processed_updates` grows by one row per change; prune by age if it ever matters.
- Feature-gate text is rendered with the gates of the pinned checkout, not of `to_commit`
  (known limitation; the next full index fixes any drift).
