# 0031 — Retries and the dead-letter topic

**Status:** accepted, 2026-12-27

## Context
Brief: "After 3 failures it goes to a failed-messages topic." Failures are either transient
(GitHub/network down, DB restart) or permanent (malformed JSON, unknown version).

## Decision
- **Attempt count in a Kafka header** (`attempt`, 1 on first delivery).
- On a transient failure with `attempt < 3`: re-publish the same key/value to the **main topic**
  with `attempt+1`, a `not-before` header (exponential back-off: 2 s, 4 s by default,
  `UPDATE_BACKOFF_SECONDS`) and the last `error`; then commit the original offset. The consumer
  sleeps until `not-before` (capped at 60 s) before processing a retry.
- On the 3rd failure: publish to **`gatekube.page-updates.dlq`** with headers `attempt`,
  `error` (≤ 500 chars, no secrets), `reason=max_attempts`, original topic/partition/offset.
- **Poison messages** (not JSON, invalid fields, tampered id, unknown version) go to the DLQ
  at once with `reason=permanent` — retrying cannot help, and they must not block the partition.
- `gatekube replay-dlq` moves dead letters back with `attempt=1` (after a fix). Replays are
  safe because processing is idempotent and the stale guard rejects outdated pages.
- Metrics: `kafka_messages_total{result}` and `dlq_messages_total{reason}`.

## Alternatives
- Separate retry topics per delay (retry-5s, retry-1m): more moving parts for one consumer.
- In-process retry loop: blocks the partition and loses the attempt count on a crash.

## Consequences
- A retried message can be overtaken by a newer update for the same page; the stale guard
  (decision 0030) makes that harmless.
- A retry sleeps inside the poll loop; `max.poll.interval.ms` (300 s) is far above the 60 s cap.
