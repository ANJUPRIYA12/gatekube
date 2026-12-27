"""confluent-kafka implementation of the Producer/Consumer interface in `bus.py`.

Producer: idempotent, acks=all, flush() raises if any delivery failed.
Consumer: auto-commit off; offsets are committed synchronously after each outcome is durable.
"""

from __future__ import annotations

import logging

from confluent_kafka import Consumer as _Consumer
from confluent_kafka import KafkaError, KafkaException, TopicPartition
from confluent_kafka import Producer as _Producer
from confluent_kafka.admin import AdminClient, NewTopic

from gatekube.updates.bus import Record

log = logging.getLogger(__name__)


class KafkaProducer:
    def __init__(self, bootstrap: str, client_id: str = "gatekube"):
        self._p = _Producer(
            {
                "bootstrap.servers": bootstrap,
                "client.id": client_id,
                "enable.idempotence": True,
                "acks": "all",
                "linger.ms": 5,
            }
        )
        self._errors: list[str] = []

    def _on_delivery(self, err, msg) -> None:
        if err is not None:
            self._errors.append(f"{msg.topic()}: {err}")

    def produce(self, topic: str, key: str | None, value: bytes, headers: dict[str, str]) -> None:
        self._p.produce(
            topic,
            key=key.encode() if key is not None else None,
            value=value,
            headers=[(k, v.encode()) for k, v in headers.items()],
            on_delivery=self._on_delivery,
        )
        self._p.poll(0)

    def flush(self, timeout: float = 30.0) -> None:
        left = self._p.flush(timeout)
        errors, self._errors = self._errors, []
        if left or errors:
            raise KafkaException(f"{left} message(s) undelivered; errors: {errors[:3]}")


class KafkaConsumer:
    def __init__(
        self,
        bootstrap: str,
        group: str,
        topic: str,
        max_poll_interval_ms: int = 300_000,
    ):
        self.topic = topic
        self._c = _Consumer(
            {
                "bootstrap.servers": bootstrap,
                "group.id": group,
                "enable.auto.commit": False,
                "auto.offset.reset": "earliest",
                "max.poll.interval.ms": max_poll_interval_ms,
            }
        )
        self._c.subscribe([topic])

    def poll(self, timeout: float) -> Record | None:
        m = self._c.poll(timeout)
        if m is None:
            return None
        if m.error():
            if m.error().code() == KafkaError._PARTITION_EOF or m.error().retriable():
                log.warning("kafka: %s", m.error())
                return None
            raise KafkaException(m.error())
        key = m.key()
        headers = {k: (v or b"").decode(errors="replace") for k, v in (m.headers() or [])}
        return Record(
            topic=m.topic(),
            key=key.decode(errors="replace") if key is not None else None,
            value=m.value() or b"",
            headers=headers,
            partition=m.partition(),
            offset=m.offset(),
        )

    def commit(self, record: Record) -> None:
        tp = TopicPartition(record.topic, record.partition, record.offset + 1)
        self._c.commit(offsets=[tp], asynchronous=False)

    def lag(self) -> dict[tuple[str, int], int]:
        """Messages behind the end of each assigned partition (committed offset based)."""
        out = {}
        parts = self._c.assignment()
        if not parts:
            return out
        for tp in self._c.committed(parts, timeout=5):
            low, high = self._c.get_watermark_offsets(tp, timeout=5, cached=False)
            done = tp.offset if tp.offset >= 0 else low
            out[(tp.topic, tp.partition)] = max(0, high - done)
        return out

    def close(self) -> None:
        self._c.close()


def ensure_topics(bootstrap: str, topics: dict[str, int], timeout: float = 30.0) -> None:
    """Create topics if missing (single-broker demo: replication factor 1)."""
    admin = AdminClient({"bootstrap.servers": bootstrap})
    existing = set(admin.list_topics(timeout=timeout).topics)
    new = [
        NewTopic(t, num_partitions=n, replication_factor=1)
        for t, n in topics.items()
        if t not in existing
    ]
    if not new:
        return
    for topic, fut in admin.create_topics(new, request_timeout=timeout).items():
        try:
            fut.result()
            log.info("created topic %s", topic)
        except KafkaException as e:
            if e.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                raise


def reachable(bootstrap: str, timeout: float = 3.0) -> bool:
    try:
        AdminClient({"bootstrap.servers": bootstrap}).list_topics(timeout=timeout)
        return True
    except KafkaException:
        return False
