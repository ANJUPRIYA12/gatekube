import json

import pytest

from gatekube.ingest.sources import Source
from gatekube.updates.bus import InMemoryBroker
from gatekube.updates.poller import Change, parse_raw_diff, poll

PIN, HEAD, NEWER = "a" * 40, "b" * 40, "c" * 40
SRC = {
    "v1.38": Source("v1.38", "main", PIN, "https://example/repo.git"),
    "v1.37": Source("v1.37", "release-1.37", "d" * 40, "https://example/repo.git"),
}


class FakeGit:
    def __init__(self, heads, changes):
        self.heads, self.changes, self.diffs = heads, changes, []

    def head(self, src):
        return self.heads[src.version]

    def changed_pages(self, src, a, b):
        self.diffs.append((src.version, a, b))
        return self.changes.get((src.version, a, b), [])


class State(dict):
    def poller_head(self, v):
        return self.get(v)

    def set_poller_head(self, v, c):
        self[v] = c


CHANGES = {
    ("v1.38", PIN, HEAD): [
        Change("M", "concepts/a.md", "1" * 40),
        Change("A", "tasks/b.md", "2" * 40),
        Change("D", "setup/c.md", "0" * 40),
    ]
}


def run_poll(git, state, **kw):
    b = InMemoryBroker()
    msgs = poll(SRC, git, state, b.producer(), "t", now="2026-12-26T10:00:00Z", **kw)
    return b, msgs


def test_first_poll_starts_at_pinned_commit_and_sends_one_message_per_page():
    git = FakeGit({"v1.38": HEAD, "v1.37": "d" * 40}, CHANGES)
    state = State()
    b, msgs = run_poll(git, state)
    assert git.diffs == [("v1.38", PIN, HEAD)]  # v1.37 unchanged: no diff at all
    recs = b.topics["t"]
    assert [r.key for r in recs] == ["v1.38:concepts/a.md", "v1.38:tasks/b.md", "v1.38:setup/c.md"]
    bodies = [json.loads(r.value) for r in recs]
    assert [m["action"] for m in bodies] == ["upsert", "upsert", "delete"]
    assert bodies[2]["content_sha"] == ""
    assert all(m["from_commit"] == PIN and m["to_commit"] == HEAD for m in bodies)
    assert all(r.headers["attempt"] == "1" for r in recs)
    assert state == {"v1.38": HEAD}  # v1.37 had nothing new
    assert len(msgs) == 3


def test_second_poll_with_same_head_sends_nothing():
    git = FakeGit({"v1.38": HEAD, "v1.37": "d" * 40}, CHANGES)
    state = State()
    run_poll(git, state)
    b, msgs = run_poll(git, state)
    assert msgs == [] and b.topics == {}


def test_next_poll_continues_from_saved_head():
    git = FakeGit({"v1.38": NEWER, "v1.37": "d" * 40}, {})
    state = State({"v1.38": HEAD})
    run_poll(git, state)
    assert git.diffs == [("v1.38", HEAD, NEWER)]


def test_since_and_to_commit_for_demos_do_not_save_state():
    git = FakeGit({"v1.38": NEWER}, {("v1.38", PIN, HEAD): CHANGES[("v1.38", PIN, HEAD)]})
    state = State()
    _, msgs = run_poll(git, state, versions=["v1.38"], since=PIN, to=HEAD)
    assert len(msgs) == 3 and state == {}


def test_page_filter():
    git = FakeGit({"v1.38": HEAD, "v1.37": "d" * 40}, CHANGES)
    _, msgs = run_poll(git, State(), page_filter=lambda p: p.startswith("tasks/"))
    assert [m.page_path for m in msgs] == ["tasks/b.md"]


def test_unknown_version_rejected():
    with pytest.raises(ValueError):
        run_poll(FakeGit({}, {}), State(), versions=["v9.99"])


def test_state_not_saved_when_publish_fails():
    class Broken:
        def produce(self, *a):
            pass

        def flush(self):
            raise RuntimeError("broker down")

    git = FakeGit({"v1.38": HEAD, "v1.37": "d" * 40}, CHANGES)
    state = State()
    with pytest.raises(RuntimeError):
        poll(SRC, git, state, Broken(), "t", now="2026-12-26T10:00:00Z")
    assert "v1.38" not in state


def test_parse_raw_diff_keeps_in_scope_markdown_only():
    z = "\0".join(
        [
            ":100644 100644 " + "1" * 40 + " " + "2" * 40 + " M",
            "content/en/docs/concepts/a.md",
            ":000000 100644 " + "0" * 40 + " " + "3" * 40 + " A",
            "content/en/docs/tasks/b.md",
            ":100644 000000 " + "4" * 40 + " " + "0" * 40 + " D",
            "content/en/docs/setup/c.md",
            ":100644 100644 " + "5" * 40 + " " + "6" * 40 + " M",
            "content/zh-cn/docs/concepts/a.md",
            ":100644 100644 " + "7" * 40 + " " + "8" * 40 + " M",
            "content/en/docs/concepts/img.svg",
            "",
        ]
    )
    assert parse_raw_diff(z) == [
        Change("M", "concepts/a.md", "2" * 40),
        Change("A", "tasks/b.md", "3" * 40),
        Change("D", "setup/c.md", "0" * 40),
    ]
