# 0035 — Kafka client library and broker image

**Status:** accepted, 2026-12-27

## Context
Checked on PyPI / Docker Hub on 2026-12-26: confluent-kafka 2.16.2 (2026-11-18, wheels for
CPython 3.9–3.15 incl. 3.13 manylinux), aiokafka 0.15.0 (2026-10-28), kafka-python 3.0.13;
`apache/kafka` image 4.4.0 (latest non-RC tag, 2026-10-22).

## Decision
- **confluent-kafka** (librdkafka): maintained by Confluent, idempotent producer, synchronous
  consumer that fits our one-message-at-a-time loop, prebuilt wheels (no compiler in the image).
- Hidden behind a 3-method interface (`produce/flush`, `poll/commit/close`) in
  `gatekube.updates.bus`; unit tests use `InMemoryBroker`.
- Producer: `enable.idempotence=true`, `acks=all`; `flush()` raises if any delivery failed.
  Consumer: `enable.auto.commit=false`, synchronous commit of `offset+1` per record.
- Broker: **official `apache/kafka:4.4.0`, single KRaft node** (no ZooKeeper) in compose and
  kind; topics created by the app (`auto.create.topics.enable=false`), 3 partitions for
  updates, 1 for the DLQ.

## Alternatives
aiokafka (asyncio; our worker is synchronous), kafka-python (pure Python, slower).
