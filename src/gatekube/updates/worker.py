"""Consume loop: process, retry with back-off, dead-letter after N failures, commit.

Delivery is at-least-once (offsets are committed only after the outcome -- applied, retry
re-published, or dead-lettered -- is durable). Together with the idempotent processor this
gives an effectively-once result in the database.
"""

from __future__ import annotations

import logging
import math
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from gatekube import observability as obs
from gatekube.updates.bus import Consumer, Producer, Record
from gatekube.updates.messages import ATTEMPT, ERROR, NOT_BEFORE, PageUpdate, PermanentError

log = logging.getLogger(__name__)
MAX_ERROR_CHARS = 500
MAX_WAIT_SECONDS = 60.0


@dataclass(frozen=True)
class Topics:
    main: str
    dlq: str


def _attempt(rec: Record) -> int:
    try:
        return max(1, int(rec.headers.get(ATTEMPT, "1")))
    except ValueError:
        return 1


def _err(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}"[:MAX_ERROR_CHARS]


class Worker:
    def __init__(
        self,
        processor,
        producer: Producer,
        topics: Topics,
        max_attempts: int = 3,
        backoff_seconds: float = 2.0,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.processor, self.producer, self.topics = processor, producer, topics
        self.max_attempts, self.backoff = max_attempts, backoff_seconds
        self.clock, self.sleep = clock, sleep

    def handle(self, rec: Record) -> str:
        """Process one record; returns the outcome. Raises only if a re-publish fails."""
        attempt = _attempt(rec)
        try:
            msg = PageUpdate.from_bytes(rec.value)
        except PermanentError as e:
            return self._dead(rec, attempt, e, "permanent")

        wait = _not_before(rec) - self.clock()
        if wait > 0:
            self.sleep(min(wait, MAX_WAIT_SECONDS))

        try:
            return self.processor.process(msg)
        except PermanentError as e:
            return self._dead(rec, attempt, e, "permanent")
        except Exception as e:  # noqa: BLE001 - any failure is retried, then dead-lettered
            if attempt >= self.max_attempts:
                return self._dead(rec, attempt, e, "max_attempts")
            delay = self.backoff * 2 ** (attempt - 1)
            log.warning(
                "update %s attempt %d failed (%s); retry in %.1fs", msg.key, attempt, _err(e), delay
            )
            headers = {
                **rec.headers,
                ATTEMPT: str(attempt + 1),
                NOT_BEFORE: f"{self.clock() + delay:.3f}",
                ERROR: _err(e),
            }
            self.producer.produce(self.topics.main, rec.key, rec.value, headers)
            return "retry"

    def _dead(self, rec: Record, attempt: int, e: BaseException, reason: str) -> str:
        log.error("dead-lettering %s after %d attempt(s): %s", rec.key, attempt, _err(e))
        headers = {
            **{k: v for k, v in rec.headers.items() if k != NOT_BEFORE},
            ATTEMPT: str(attempt),
            ERROR: _err(e),
            "reason": reason,
            "original-topic": rec.topic,
            "original-partition": str(rec.partition),
            "original-offset": str(rec.offset),
            "failed-at": f"{self.clock():.3f}",
        }
        self.producer.produce(self.topics.dlq, rec.key, rec.value, headers)
        obs.DLQ_MESSAGES.labels(reason=reason).inc()
        return "dlq"


def run(
    consumer: Consumer,
    worker: Worker,
    producer: Producer,
    max_messages: int | None = None,
    idle_polls: int | None = None,
    poll_timeout: float = 1.0,
    should_stop: Callable[[], bool] = lambda: False,
) -> dict[str, int]:
    """Consume until stopped. `idle_polls`: stop after that many empty polls in a row."""
    stats: Counter[str] = Counter()
    idle = 0
    while not should_stop():
        rec = consumer.poll(poll_timeout)
        if rec is None:
            idle += 1
            if idle_polls is not None and idle >= idle_polls:
                break
            continue
        idle = 0
        outcome = worker.handle(rec)
        producer.flush()  # a retry / DLQ copy must be durable before we move past it
        consumer.commit(rec)
        obs.KAFKA_MESSAGES.labels(result=outcome).inc()
        stats[outcome] += 1
        if max_messages is not None and sum(stats.values()) >= max_messages:
            break
    return dict(stats)


def replay_dlq(
    consumer: Consumer,
    producer: Producer,
    topics: Topics,
    limit: int | None = None,
    idle_polls: int = 3,
    poll_timeout: float = 1.0,
) -> int:
    """Move dead letters back to the main topic with a fresh attempt count."""
    n, idle = 0, 0
    while limit is None or n < limit:
        rec = consumer.poll(poll_timeout)
        if rec is None:
            idle += 1
            if idle >= idle_polls:
                break
            continue
        idle = 0
        headers = {
            ATTEMPT: "1",
            "replayed-from": f"{rec.topic}/{rec.partition}/{rec.offset}",
        }
        producer.produce(topics.main, rec.key, rec.value, headers)
        producer.flush()
        consumer.commit(rec)
        n += 1
    return n


def _not_before(rec: Record) -> float:
    """Our own retry header. Anything that isn't a finite number (a hand-made or hostile
    message) is ignored: it must never crash the consumer or stall it."""
    try:
        v = float(rec.headers.get(NOT_BEFORE, "0") or 0)
    except (TypeError, ValueError):
        log.warning("ignoring bad %s header %r", NOT_BEFORE, rec.headers.get(NOT_BEFORE)[:40])
        return 0.0
    return v if math.isfinite(v) else 0.0
