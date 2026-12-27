"""GitCli / GitPageSource against a local repository (no network)."""

import subprocess

import pytest

from gatekube.ingest.sources import Source
from gatekube.updates.messages import git_blob_sha
from gatekube.updates.pages import GitPageSource
from gatekube.updates.poller import Change, GitCli


def git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def upstream(tmp_path):
    up = tmp_path / "up"
    docs = up / "content/en/docs"
    (docs / "concepts").mkdir(parents=True)
    (docs / "tasks").mkdir()
    git(up, "init", "-q", "-b", "main")
    git(up, "config", "user.email", "t@example.com")
    git(up, "config", "user.name", "t")
    git(up, "config", "uploadpack.allowFilter", "true")
    git(up, "config", "uploadpack.allowAnySHA1InWant", "true")
    (docs / "concepts/a.md").write_text("# A\n\nold\n")
    (docs / "tasks/gone.md").write_text("# Gone\n")
    (up / "README.md").write_text("x")
    git(up, "add", ".")
    git(up, "commit", "-q", "-m", "one")
    c1 = git(up, "rev-parse", "HEAD")
    (docs / "concepts/a.md").write_text("# A\n\nnew\n")
    (docs / "tasks/gone.md").unlink()
    (docs / "concepts/new.md").write_text("# New\n")
    (up / "README.md").write_text("y")
    git(up, "add", "-A")
    git(up, "commit", "-q", "-m", "two")
    c2 = git(up, "rev-parse", "HEAD")
    return up, c1, c2


def test_head_and_changed_pages(upstream, tmp_path):
    up, c1, c2 = upstream
    src = Source("v1.38", "main", c1, up.as_uri())
    g = GitCli(tmp_path / "data")
    assert g.head(src) == c2
    changes = g.changed_pages(src, c1, c2)
    new_blob = git(up, "rev-parse", f"{c2}:content/en/docs/concepts/a.md")
    assert sorted(changes) == sorted(
        [
            Change("M", "concepts/a.md", new_blob),
            Change(
                "A",
                "concepts/new.md",
                git(up, "rev-parse", f"{c2}:content/en/docs/concepts/new.md"),
            ),
            Change("D", "tasks/gone.md", "0" * 40),
        ]
    )


def test_page_source_reads_page_at_commit(upstream, tmp_path):
    up, c1, c2 = upstream
    src = Source("v1.38", "main", c1, up.as_uri())
    pages = GitPageSource(tmp_path / "data", {"v1.38": src})
    old = pages.get("v1.38", "concepts/a.md", c1)
    new = pages.get("v1.38", "concepts/a.md", c2)
    assert old == b"# A\n\nold\n" and new == b"# A\n\nnew\n"
    assert git_blob_sha(new) == git(up, "rev-parse", f"{c2}:content/en/docs/concepts/a.md")
    with pytest.raises(FileNotFoundError):
        pages.get("v1.38", "tasks/gone.md", c2)
