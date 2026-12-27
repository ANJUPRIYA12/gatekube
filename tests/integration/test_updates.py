"""The update consumer against real Postgres: replaying a message changes nothing."""

import pytest

from gatekube.ingest.chunk import VersionContext, chunk_page
from gatekube.updates.bus import InMemoryBroker
from gatekube.updates.messages import PageUpdate
from gatekube.updates.processor import UpdateProcessor
from gatekube.updates.worker import Topics, Worker, run
from tests.fakes import FakeEmbedder
from tests.updates.fakes import FakePages

pytestmark = pytest.mark.integration

PAGE, OTHER = "concepts/workloads/pods/_index.md", "tasks/run/x.md"
C0, C1, C2 = "0" * 40, "1" * 40, "2" * 40
V1 = "---\ntitle: Pods\n---\nIntro text.\n\n## Using Pods\n\nOld body.\n"
V2 = "---\ntitle: Pods\n---\nIntro text.\n\n## Using Pods\n\nNew body.\n\n## Extra\n\nMore.\n"
OTHER_TEXT = "---\ntitle: X\n---\nShared intro.\n\n## Steps\n\nDo it.\n"
T = Topics("u", "u.dlq")


def snapshot(store):
    q = {
        "sections": "SELECT hash, md5(text), embedding IS NOT NULL FROM sections ORDER BY hash",
        "refs": "SELECT version, page_path, anchor, part, hash FROM section_refs "
        "ORDER BY 1, 2, 3, 4",
        "processed": "SELECT message_id, outcome, processed_at FROM processed_updates ORDER BY 1",
        "page_state": "SELECT * FROM page_state ORDER BY 1, 2",
    }
    out = {}
    with store.conn.cursor() as cur:
        for k, sql in q.items():
            cur.execute(sql)
            out[k] = cur.fetchall()
    return out


@pytest.fixture
def seeded(store):
    ctx = VersionContext("v1.38")
    secs = chunk_page(V1, ctx, PAGE) + chunk_page(OTHER_TEXT, ctx, OTHER)
    store.sync_version("v1.38", secs)
    store.sync_version("v1.37", chunk_page(OTHER_TEXT, VersionContext("v1.37"), OTHER))
    pages = FakePages()
    proc = UpdateProcessor(
        store, FakeEmbedder(), pages, lambda v: VersionContext(v), versions=("v1.38", "v1.37")
    )
    return store, pages, proc


def msg(to, sha, action="upsert", polled="2026-12-26T10:00:00Z", page=PAGE):
    return PageUpdate("v1.38", page, C0, to, action, sha, polled)


def test_replay_changes_nothing(seeded):
    store, pages, proc = seeded
    m = msg(C1, pages.add("v1.38", PAGE, C1, V2))
    assert proc.process(m) == "applied"
    after_first = snapshot(store)
    assert proc.process(m) == "duplicate"
    assert snapshot(store) == after_first
    [extra] = store.section_by_ref("v1.38", PAGE, "extra")
    assert "More." in extra.text
    assert [s.anchor for s in store.sections("v1.38") if s.page_path == PAGE] == [
        "",
        "extra",
        "using-pods",
    ]
    # other page and other version untouched
    assert {s.page_path for s in store.sections("v1.37")} == {OTHER}
    assert store.counts()["embedded_texts"] == store.counts()["stored_texts"]


def test_replay_through_kafka_worker_twice(seeded):
    store, pages, proc = seeded
    m = msg(C1, pages.add("v1.38", PAGE, C1, V2))
    b = InMemoryBroker()
    prod = b.producer()
    w = Worker(proc, prod, T, sleep=lambda s: None)
    prod.produce(T.main, m.key, m.to_bytes(), {})
    assert run(b.consumer(T.main, "g"), w, prod, idle_polls=1) == {"applied": 1}
    first = snapshot(store)
    prod.produce(T.main, m.key, m.to_bytes(), {})  # e.g. the poller ran twice
    assert run(b.consumer(T.main, "g"), w, prod, idle_polls=1) == {"duplicate": 1}
    assert snapshot(store) == first


def test_delete_removes_page_and_orphan_texts(seeded):
    store, pages, proc = seeded
    old_texts = {s.text for s in store.sections("v1.38") if s.page_path == PAGE}
    assert proc.process(msg(C2, "", action="delete")) == "applied"
    assert not [s for s in store.sections("v1.38") if s.page_path == PAGE]
    with store.conn.cursor() as cur:
        cur.execute("SELECT text FROM sections")
        remaining = {r[0] for r in cur.fetchall()}
    assert not (old_texts & remaining)


def test_failures_go_to_dlq_and_leave_db_unchanged(seeded):
    store, pages, proc = seeded
    pages.fail_times = 99
    m = msg(C1, pages.add("v1.38", PAGE, C1, V2))
    before = snapshot(store)
    b = InMemoryBroker()
    prod = b.producer()
    w = Worker(proc, prod, T, sleep=lambda s: None)
    prod.produce(T.main, m.key, m.to_bytes(), {})
    assert run(b.consumer(T.main, "g"), w, prod, idle_polls=1) == {"retry": 2, "dlq": 1}
    assert snapshot(store) == before
    assert len(b.topics[T.dlq]) == 1


def test_stale_message_after_newer(seeded):
    store, pages, proc = seeded
    new = msg(C2, pages.add("v1.38", PAGE, C2, V2), polled="2026-12-26T12:00:00Z")
    old = msg(C1, pages.add("v1.38", PAGE, C1, V1 + "\nchanged\n"), polled="2026-12-26T09:00:00Z")
    proc.process(new)
    refs = snapshot(store)["refs"]
    assert proc.process(old) == "stale"
    assert snapshot(store)["refs"] == refs


def test_poller_head_roundtrip(store):
    assert store.poller_head("v1.38") is None
    store.set_poller_head("v1.38", C1)
    store.set_poller_head("v1.38", C2)
    assert store.poller_head("v1.38") == C2


def test_replace_page_rejects_other_pages(store):
    ctx = VersionContext("v1.38")
    with pytest.raises(ValueError):
        store.replace_page("v1.38", PAGE, chunk_page(OTHER_TEXT, ctx, OTHER))
