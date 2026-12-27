"""A tiny message-bus interface, so the worker logic is tested without a broker.

`gatekube.updates.kafka` implements it with confluent-kafka; `InMemoryBroker` is the fake.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Record:
    topic: str
    key: str | None
    value: bytes
    headers: dict[str, str] = field(default_factory=dict)
    partition: int = 0
    offset: int = 0


class Producer(Protocol):
    def produce(self, topic: str, key: str | None, value: bytes, headers: dict[str, str]) -> None:
        """Queue a message. Delivery is only guaranteed after flush()."""

    def flush(self) -> None:
        """Block until every queued message is acknowledged; raise if any failed."""


class Consumer(Protocol):
    def poll(self, timeout: float) -> Record | None: ...

    def commit(self, record: Record) -> None:
        """Synchronously commit the offset after `record`."""

    def close(self) -> None: ...


class InMemoryBroker:
    """Single-partition topics in a list; committed offsets per (group, topic)."""

    def __init__(self) -> None:
        self.topics: dict[str, list[Record]] = {}
        self.committed: dict[tuple[str, str], int] = {}

    def producer(self) -> MemoryProducer:
        return MemoryProducer(self)

    def consumer(self, topic: str, group: str) -> MemoryConsumer:
        return MemoryConsumer(self, topic, group)


class MemoryProducer:
    def __init__(self, broker: InMemoryBroker):
        self.broker = broker

    def produce(self, topic, key, value, headers) -> None:
        log = self.broker.topics.setdefault(topic, [])
        log.append(Record(topic, key, bytes(value), dict(headers), 0, len(log)))

    def flush(self) -> None:
        pass


class MemoryConsumer:
    def __init__(self, broker: InMemoryBroker, topic: str, group: str):
        self.broker, self.topic, self.group = broker, topic, group
        self.position = broker.committed.get((group, topic), 0)

    def poll(self, timeout: float) -> Record | None:
        log = self.broker.topics.get(self.topic, [])
        if self.position >= len(log):
            return None
        rec = log[self.position]
        self.position += 1
        return rec

    def commit(self, record: Record) -> None:
        self.broker.committed[(self.group, self.topic)] = record.offset + 1

    def close(self) -> None:
        pass
