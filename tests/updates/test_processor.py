import pytest

from gatekube.ingest.chunk import VersionContext
from gatekube.updates.messages import PageUpdate, PermanentError
from gatekube.updates.processor import ContentMismatch, UpdateProcessor
from tests.fakes import FakeEmbedder
from tests.updates.fakes import FakePages, FakeStore

PAGE = "concepts/workloads/pods/_index.md"
C1, C2, C0 = "1" * 40, "2" * 40, "0" * 40
V1 = "---\ntitle: Pods\n---\nIntro text.\n\n## Using Pods\n\nOld body.\n"
V2 = "---\ntitle: Pods\n---\nIntro text.\n\n## Using Pods\n\nNew body.\n\n## Extra\n\nMore.\n"


def make(pages=None, page_filter=None):
    store = FakeStore()
    pages = pages or FakePages()
    proc = UpdateProcessor(
        store,
        FakeEmbedder(),
        pages,
        context_for=lambda v: VersionContext(v),
        versions=("v1.38", "v1.37"),
        page_filter=page_filter,
    )
    return store, pages, proc


def upd(to, sha, action="upsert", polled="2026-12-26T10:00:00Z", page=PAGE, version="v1.38"):
    return PageUpdate(version, page, C0, to, action, sha, polled)


def test_upsert_applies_sections_and_embeds():
    store, pages, proc = make()
    sha = pages.add("v1.38", PAGE, C1, V1)
    assert proc.process(upd(C1, sha)) == "applied"
    anchors = sorted(k[2] for k in store.refs)
    assert anchors == ["", "using-pods"]
    assert set(store.embeddings) == set(store.texts)
    assert len(store.processed) == 1


def test_same_message_twice_changes_nothing():
    store, pages, proc = make()
    sha = pages.add("v1.38", PAGE, C1, V1)
    m = upd(C1, sha)
    proc.process(m)
    before = store.snapshot()
    calls = pages.calls
    assert proc.process(m) == "duplicate"
    assert store.snapshot() == before
    assert pages.calls == calls  # no refetch


def test_update_replaces_only_that_page_and_prunes_old_text():
    store, pages, proc = make()
    proc.process(upd(C1, pages.add("v1.38", PAGE, C1, V1)))
    other = "concepts/other.md"
    proc.process(
        upd(C1, pages.add("v1.38", other, C1, "---\ntitle: O\n---\nkeep me\n"), page=other)
    )
    proc.process(upd(C2, pages.add("v1.38", PAGE, C2, V2), polled="2026-12-26T11:00:00Z"))
    assert {k[2] for k in store.refs if k[1] == PAGE} == {"", "using-pods", "extra"}
    assert any("keep me" in t for t in store.texts.values())
    assert not any("Old body" in t for t in store.texts.values())


def test_delete_removes_page():
    store, pages, proc = make()
    proc.process(upd(C1, pages.add("v1.38", PAGE, C1, V1)))
    assert proc.process(upd(C2, "", action="delete", polled="2026-12-26T11:00:00Z")) == "applied"
    assert not [k for k in store.refs if k[1] == PAGE]
    assert store.texts == {}
    assert proc.process(upd(C2, "", action="delete", polled="2026-12-26T11:00:00Z")) == "duplicate"


def test_older_poll_is_stale_and_ignored():
    store, pages, proc = make()
    new = upd(C2, pages.add("v1.38", PAGE, C2, V2), polled="2026-12-26T11:00:00Z")
    old = upd(C1, pages.add("v1.38", PAGE, C1, V1), polled="2026-12-26T10:00:00Z")
    proc.process(new)
    refs = dict(store.refs)
    assert proc.process(old) == "stale"
    assert store.refs == refs
    assert proc.process(old) == "duplicate"


def test_content_mismatch_raises_and_changes_nothing():
    store, pages, proc = make()
    pages.add("v1.38", PAGE, C1, V1)
    with pytest.raises(ContentMismatch):
        proc.process(upd(C1, "f" * 40))
    assert store.refs == {} and store.processed == {}


def test_fetch_failure_propagates_without_marking():
    store, pages, proc = make(pages=FakePages(fail_times=1))
    sha = pages.add("v1.38", PAGE, C1, V1)
    with pytest.raises(ConnectionError):
        proc.process(upd(C1, sha))
    assert store.processed == {}
    assert proc.process(upd(C1, sha)) == "applied"


def test_unknown_version_is_permanent():
    store, pages, proc = make()
    with pytest.raises(PermanentError):
        proc.process(upd(C1, "f" * 40, version="v1.20"))


def test_page_filter_skips_and_records():
    store, pages, proc = make(page_filter=lambda p: p.startswith("tasks/"))
    m = upd(C1, pages.add("v1.38", PAGE, C1, V1))
    assert proc.process(m) == "skipped"
    assert store.refs == {} and m.message_id in store.processed
    assert pages.calls == 0
