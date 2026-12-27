import pytest

from gatekube.db.store import SyncStats
from tests.helpers import sec

pytestmark = pytest.mark.integration


def _count(store, table):
    with store.conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {table}")
        return cur.fetchone()[0]


def test_shared_text_stored_once(store):
    store.sync_version("v1.37", [sec("v1.37")])
    store.sync_version("v1.36", [sec("v1.36")])
    assert _count(store, "sections") == 1
    assert _count(store, "section_refs") == 2


def test_second_sync_is_noop(store):
    secs = [sec("v1.38", anchor="a", text="one"), sec("v1.38", anchor="b", text="two")]
    first = store.sync_version("v1.38", secs)
    assert first == SyncStats(new_texts=2, reused_texts=0, refs_added=2, refs_removed=0)
    second = store.sync_version("v1.38", secs)
    assert second == SyncStats(new_texts=0, reused_texts=2, refs_added=0, refs_removed=0)


def test_changed_and_removed_sections(store):
    x, y = sec("v1.37", anchor="x", text="xx"), sec("v1.37", anchor="y", text="yy")
    store.sync_version("v1.37", [x, y])
    store.sync_version(
        "v1.38", [sec("v1.38", anchor="x", text="xx"), sec("v1.38", anchor="y", text="yy")]
    )
    stats = store.sync_version("v1.38", [sec("v1.38", anchor="y", text="yy changed")])
    assert stats.refs_removed == 2 and stats.refs_added == 1 and stats.new_texts == 1
    assert store.refs("v1.38") == {("concepts/p.md", "y", 0)}
    assert store.refs("v1.37") == {("concepts/p.md", "x", 0), ("concepts/p.md", "y", 0)}
    # "xx" and "yy" still used by v1.37, so nothing is orphaned
    assert store.prune_orphans() == 0
    store.sync_version("v1.37", [])
    assert store.prune_orphans() == 2
    assert _count(store, "sections") == 1


def test_only_new_hashes_need_embedding(store):
    store.sync_version("v1.38", [sec("v1.38", anchor="a", text="one")])
    missing = store.hashes_missing_embeddings()
    assert len(missing) == 1
    store.set_embeddings([(missing[0][0], [0.1] * 384)])
    store.sync_version(
        "v1.38", [sec("v1.38", anchor="a", text="one"), sec("v1.38", anchor="b", text="two")]
    )
    missing = store.hashes_missing_embeddings()
    assert [t for _, t in missing] == ["two"]


def test_sections_for_refs_roundtrip(store):
    s = sec("v1.36", anchor="a", text="hello")
    store.sync_version("v1.36", [s])
    got = store.section_by_ref("v1.36", "concepts/p.md", "a")
    assert got == [s]


def test_writes_are_committed_and_visible_to_other_connections(store):
    """Regression: a read before a write must not leave writes in an uncommitted transaction."""
    from gatekube.db.store import Store
    from tests.integration.conftest import BASE_URL

    store.sync_version("v1.38", [sec("v1.38", anchor="a", text="one")])
    ((h, _),) = store.hashes_missing_embeddings()
    store.set_embeddings([(h, [0.1] * 384)])
    store.prune_orphans()
    other = Store(BASE_URL, schema=store.schema)
    try:
        assert other.hashes_missing_embeddings() == []
        assert other.refs("v1.38") == {("concepts/p.md", "a", 0)}
    finally:
        other.close()


def test_thread_local_connection_recovers_after_server_drops_it():
    """After the DB restarts (backend killed), the next call fails once, then reconnects."""
    import psycopg
    import pytest

    from gatekube.db.connection import ThreadLocalConnection

    from .conftest import BASE_URL

    tl = ThreadLocalConnection(lambda: psycopg.connect(BASE_URL, autocommit=True))
    pid = tl.execute("SELECT pg_backend_pid()").fetchone()[0]
    with psycopg.connect(BASE_URL, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    with pytest.raises(psycopg.OperationalError):
        tl.execute("SELECT 1")
    assert tl.execute("SELECT 1").fetchone()[0] == 1
    assert tl.open_connections == 1
    tl.close()
