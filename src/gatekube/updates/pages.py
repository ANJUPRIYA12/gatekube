"""Where the consumer gets a page's content at a given commit.

- `GitPageSource`: a blob-less clone (`--filter=blob:none`): commits and trees only; git fetches
  the single blob it needs on `git show`. Default.
- `HttpPageSource`: raw.githubusercontent.com, when git is not available.
"""

from __future__ import annotations

import subprocess  # noqa: S404
from functools import lru_cache
from pathlib import Path

import httpx

from gatekube.ingest.chunk import VersionContext
from gatekube.ingest.corpus import load_feature_gates
from gatekube.ingest.sources import DOCS_PREFIX, FEATURE_GATES_DIR, Source, fetch


class GitError(RuntimeError):
    pass


def _run(cwd: Path, *args: str, text: bool = True):
    p = subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=cwd,
        capture_output=True,
        text=text,
    )
    if p.returncode != 0:
        err = p.stderr if text else p.stderr.decode(errors="replace")
        raise GitError(f"git {args[0]} failed: {err.strip()[:300]}")
    return p.stdout


class ObjectRepo:
    """One blob-less repository holding the commits we need (shared by all versions)."""

    def __init__(self, path: Path, url: str):
        self.path, self.url = Path(path), url

    def ensure(self) -> None:
        if (self.path / "HEAD").exists():
            return
        self.path.mkdir(parents=True, exist_ok=True)
        _run(self.path, "init", "-q", "--bare")
        _run(self.path, "remote", "add", "origin", self.url)
        _run(self.path, "config", "remote.origin.promisor", "true")
        _run(self.path, "config", "remote.origin.partialclonefilter", "blob:none")

    def has_commit(self, commit: str) -> bool:
        try:
            _run(self.path, "cat-file", "-e", f"{commit}^{{commit}}")
            return True
        except GitError:
            return False

    def fetch(self, *commits: str) -> None:
        self.ensure()
        missing = [c for c in commits if not self.has_commit(c)]
        if missing:
            _run(self.path, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", *missing)

    def show(self, commit: str, path: str) -> bytes:
        self.fetch(commit)
        try:
            return _run(self.path, "show", f"{commit}:{path}", text=False)
        except GitError as e:
            if "does not exist" in str(e) or "exists on disk, but not in" in str(e):
                raise FileNotFoundError(f"{path}@{commit[:12]}") from e
            raise

    def diff_raw(self, a: str, b: str, *paths: str) -> str:
        self.fetch(a, b)
        return _run(
            self.path, "diff", "--raw", "--no-renames", "--no-abbrev", "-z", a, b, "--", *paths
        )

    def ls_remote_head(self, branch: str) -> str:
        self.ensure()
        out = _run(self.path, "ls-remote", self.url, f"refs/heads/{branch}")
        if not out.strip():
            raise GitError(f"branch {branch} not found on {self.url}")
        return out.split()[0]


def object_repo(data_dir: Path, url: str) -> ObjectRepo:
    return ObjectRepo(Path(data_dir) / "_objects.git", url)


class GitPageSource:
    def __init__(self, data_dir: Path, sources: dict[str, Source]):
        self.sources = sources
        url = next(iter(sources.values())).repo
        self.repo = object_repo(data_dir, url)

    def get(self, version: str, page_path: str, commit: str) -> bytes:
        return self.repo.show(commit, DOCS_PREFIX + page_path)


class HttpPageSource:
    def __init__(self, base_url: str, timeout: float = 20.0):
        self.base_url, self.timeout = base_url.rstrip("/"), timeout

    def get(self, version: str, page_path: str, commit: str) -> bytes:
        url = f"{self.base_url}/{commit}/{DOCS_PREFIX}{page_path}"
        r = httpx.get(url, timeout=self.timeout, follow_redirects=True)
        if r.status_code == 404:
            raise FileNotFoundError(f"{page_path}@{commit[:12]}")
        r.raise_for_status()
        return r.content


def context_loader(data_dir: Path, sources: dict[str, Source]):
    """VersionContext per version, with the feature gates of the pinned checkout."""

    @lru_cache
    def ctx(version: str) -> VersionContext:
        vdir = Path(data_dir) / version
        if not (vdir / FEATURE_GATES_DIR).exists():
            fetch(sources[version], Path(data_dir))
        return VersionContext(version=version, feature_gates=load_feature_gates(vdir))

    return ctx
