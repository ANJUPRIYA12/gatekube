"""Real broker (docker compose up -d kafka) + real Postgres: retry, DLQ, idempotent replay."""

import os
import uuid

import pytest

from gatekube.ingest.chunk import VersionContext
from gatekube.updates.messages import PageUpdate
from gatekube.updates.processor import UpdateProcessor
from gatekube.updates.worker import Topics, Worker, replay_dlq, run
from tests.fakes import FakeEmbedder
from tests.updates.fakes import FakePages

BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092")
pytestmark = [pytest.mark.integration, pytest.mark.kafka]

kafka = pytest.importorskip("gatekube.updates.kafka")
if not kafka.reachable(BOOTSTRAP):
    pytest.skip(f"no Kafka broker at {BOOTSTRAP}", allow_module_level=True)

PAGE = "concepts/policy/resource-quotas.md"
C0, C1 = "0" * 40, "1" * 40
TEXT = "---\ntitle: Resource Quotas\n---\nIntro.\n\n## Scopes\n\n* `count/pods`\n"


@pytest.fixture
def topics():
    sfx = uuid.uuid4().hex[:8]
    t = Topics(f"test.updates.{sfx}", f"test.updates.{sfx}.dlq")
    kafka.ensure_topics(BOOTSTRAP, {t.main: 2, t.dlq: 1})
    return t


def drain(t, group, worker, producer, idle=5):
    c = kafka.KafkaConsumer(BOOTSTRAP, group, t.main)
    try:
        return run(c, worker, producer, idle_polls=idle)
    finally:
        c.close()


def test_apply_replay_poison_and_dlq(store, topics):
    pages = FakePages()
    sha = pages.add("v1.38", PAGE, C1, TEXT)
    proc = UpdateProcessor(store, FakeEmbedder(), pages, lambda v: VersionContext(v), ("v1.38",))
    prod = kafka.KafkaProducer(BOOTSTRAP)
    worker = Worker(proc, prod, topics, backoff_seconds=0.2)
    m = PageUpdate("v1.38", PAGE, C0, C1, "upsert", sha, "2026-12-26T10:00:00Z")
    group = "g-" + uuid.uuid4().hex[:6]

    # 1) apply once
    prod.produce(topics.main, m.key, m.to_bytes(), {"attempt": "1"})
    prod.flush()
    assert drain(topics, group, worker, prod) == {"applied": 1}
    refs = store.refs("v1.38")
    assert {r[1] for r in refs} == {"", "scopes"}

    # 2) the same message again (e.g. poller ran twice): nothing changes
    prod.produce(topics.main, m.key, m.to_bytes(), {"attempt": "1"})
    prod.flush()
    assert drain(topics, group, worker, prod) == {"duplicate": 1}
    assert store.refs("v1.38") == refs

    # 3) poison pill and a message whose fetch always fails -> DLQ, offsets committed
    bad = PageUpdate("v1.38", PAGE, C0, "2" * 40, "upsert", "f" * 40, "2026-12-26T11:00:00Z")
    prod.produce(topics.main, "poison", b"{oops", {})
    prod.produce(topics.main, bad.key, bad.to_bytes(), {"attempt": "1"})
    prod.flush()
    stats = drain(topics, group, worker, prod)
    assert stats == {"dlq": 2, "retry": 2}
    assert store.refs("v1.38") == refs

    # nothing left for the group: committed offsets reached the end
    assert drain(topics, group, worker, prod, idle=3) == {}

    # 4) DLQ holds both, with reasons
    peek = kafka.KafkaConsumer(BOOTSTRAP, "peek-" + uuid.uuid4().hex[:6], topics.dlq)
    seen = []
    for _ in range(20):
        r = peek.poll(1.0)
        if r:
            seen.append(r)
        if len(seen) == 2:
            break
    peek.close()
    assert sorted(r.headers["reason"] for r in seen) == ["max_attempts", "permanent"]
    assert {r.headers["attempt"] for r in seen if r.headers["reason"] == "max_attempts"} == {"3"}

    # 5) replay the DLQ: both come back with attempt=1 and dead-letter again (still broken)
    rc = kafka.KafkaConsumer(BOOTSTRAP, "replay-" + uuid.uuid4().hex[:6], topics.dlq)
    try:
        assert replay_dlq(rc, prod, topics, idle_polls=3) == 2
    finally:
        rc.close()
    assert drain(topics, group, worker, prod) == {"dlq": 2, "retry": 2}
