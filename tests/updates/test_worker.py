import json

from gatekube.updates.bus import InMemoryBroker
from gatekube.updates.messages import PageUpdate, PermanentError
from gatekube.updates.worker import Topics, Worker, replay_dlq, run

T = Topics(main="updates", dlq="updates.dlq")
MSG = PageUpdate(
    "v1.38", "concepts/a.md", "0" * 40, "1" * 40, "upsert", "2" * 40, "2026-12-26T10:00:00Z"
)


class Proc:
    """Fails `fails` times, then returns 'applied' (or 'duplicate' once seen)."""

    def __init__(self, fails=0, exc=None):
        self.fails, self.exc = fails, exc or RuntimeError("boom")
        self.seen, self.calls = set(), 0

    def process(self, msg):
        self.calls += 1
        if self.fails:
            self.fails -= 1
            raise self.exc
        if msg.message_id in self.seen:
            return "duplicate"
        self.seen.add(msg.message_id)
        return "applied"


class Clock:
    def __init__(self):
        self.t, self.slept = 1000.0, []

    def time(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def setup(proc, max_attempts=3):
    b = InMemoryBroker()
    clock = Clock()
    prod = b.producer()
    w = Worker(
        proc,
        prod,
        T,
        max_attempts=max_attempts,
        backoff_seconds=2.0,
        clock=clock.time,
        sleep=clock.sleep,
    )
    return b, prod, w, clock


def drain(b, w, prod, group="g"):
    c = b.consumer(T.main, group)
    return run(c, w, prod, idle_polls=1)


def test_success_commits_offset():
    b, prod, w, _ = setup(Proc())
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    stats = drain(b, w, prod)
    assert stats["applied"] == 1
    assert b.committed[("g", T.main)] == 1
    assert b.topics.get(T.dlq, []) == []


def test_redelivery_is_duplicate():
    proc = Proc()
    b, prod, w, _ = setup(proc)
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    stats = drain(b, w, prod)
    assert stats == {"applied": 1, "duplicate": 1}


def test_two_failures_then_success_with_backoff():
    b, prod, w, clock = setup(Proc(fails=2))
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    stats = drain(b, w, prod)
    assert stats == {"retry": 2, "applied": 1}
    attempts = [r.headers.get("attempt", "1") for r in b.topics[T.main]]
    assert attempts == ["1", "2", "3"]
    assert clock.slept == [2.0, 4.0]  # exponential back-off before attempts 2 and 3
    assert b.topics.get(T.dlq, []) == []


def test_three_failures_go_to_dlq_with_error():
    proc = Proc(fails=99)
    b, prod, w, _ = setup(proc)
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    stats = drain(b, w, prod)
    assert stats == {"retry": 2, "dlq": 1}
    assert proc.calls == 3
    [dead] = b.topics[T.dlq]
    assert dead.value == MSG.to_bytes() and dead.key == MSG.key
    assert dead.headers["attempt"] == "3"
    assert "boom" in dead.headers["error"]
    assert b.committed[("g", T.main)] == 3  # all offsets committed; nothing stuck


def test_poison_message_goes_straight_to_dlq():
    proc = Proc()
    b, prod, w, _ = setup(proc)
    prod.produce(T.main, "x", b"{not json", {})
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    stats = drain(b, w, prod)
    assert stats == {"dlq": 1, "applied": 1}  # the poison pill does not block the partition
    assert proc.calls == 1
    [dead] = b.topics[T.dlq]
    assert dead.value == b"{not json"
    assert dead.headers["reason"] == "permanent"


def test_permanent_error_skips_retries():
    proc = Proc(fails=1, exc=PermanentError("unknown version"))
    b, prod, w, _ = setup(proc)
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    assert drain(b, w, prod) == {"dlq": 1}
    assert proc.calls == 1


def test_crash_before_commit_redelivers():
    b, prod, w, _ = setup(Proc())
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    c = b.consumer(T.main, "g")
    rec = c.poll(0)
    w.handle(rec)  # processed, but the process "dies" before committing
    c.close()
    stats = drain(b, w, prod)
    assert stats == {"duplicate": 1}  # redelivered, handled idempotently


def test_huge_error_is_truncated_and_headers_are_strings():
    proc = Proc(fails=99, exc=RuntimeError("x" * 5000))
    b, prod, w, _ = setup(proc, max_attempts=1)
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    drain(b, w, prod)
    [dead] = b.topics[T.dlq]
    assert len(dead.headers["error"]) <= 500
    assert all(isinstance(v, str) for v in dead.headers.values())


def test_replay_dlq_republishes_with_fresh_attempts():
    proc = Proc(fails=3)
    b, prod, w, _ = setup(proc)
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {})
    drain(b, w, prod)
    assert len(b.topics[T.dlq]) == 1
    n = replay_dlq(b.consumer(T.dlq, "replay"), prod, T, idle_polls=1)
    assert n == 1
    assert b.topics[T.main][-1].headers["attempt"] == "1"
    assert json.loads(b.topics[T.main][-1].value)["page_path"] == "concepts/a.md"
    assert drain(b, w, prod) == {"applied": 1}
    assert replay_dlq(b.consumer(T.dlq, "replay"), prod, T, idle_polls=1) == 0


def test_bad_not_before_header_is_ignored_not_a_crash():
    """Security review SEC-04: a non-number or infinite not-before header must not crash-loop."""
    proc = Proc()
    b, prod, w, clock = setup(proc)
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {"not-before": "abc"})
    prod.produce(T.main, MSG.key, MSG.to_bytes(), {"not-before": "inf"})
    assert drain(b, w, prod) == {"applied": 1, "duplicate": 1}
    assert clock.slept == []
