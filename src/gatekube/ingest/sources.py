"""Pinned doc sources and fetching them with plain git (no API token needed)."""

from __future__ import annotations

import re
import subprocess  # noqa: S404
from dataclasses import dataclass
from pathlib import Path

import yaml

DOCS_PREFIX = "content/en/docs/"
SECTIONS = ("concepts", "tasks", "setup")
# Used only to resolve {{< feature-state feature_gate_name=... >}}; not indexed.
FEATURE_GATES_DIR = "content/en/docs/reference/command-line-tools-reference/feature-gates"
_SHA = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class Source:
    version: str
    branch: str
    commit: str
    repo: str


def load_sources(path: str | Path) -> dict[str, Source]:
    data = yaml.safe_load(Path(path).read_text())
    out: dict[str, Source] = {}
    for item in data["sources"]:
        commit = str(item["commit"])
        if not _SHA.match(commit):
            raise ValueError(f"commit for {item['version']} must be 40 hex chars")
        if item["version"] in out:
            raise ValueError(f"duplicate version {item['version']}")
        out[item["version"]] = Source(item["version"], item["branch"], commit, data["repo"])
    return out


def in_scope(repo_path: str) -> bool:
    if not repo_path.startswith(DOCS_PREFIX) or not repo_path.endswith(".md"):
        return False
    rest = repo_path[len(DOCS_PREFIX) :]
    return "/" in rest and rest.split("/", 1)[0] in SECTIONS


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,  # noqa: S607
    ).stdout


def fetch(source: Source, dest: Path) -> Path:
    """Check out only the in-scope docs of `source` at its pinned commit.

    Returns the version directory; docs live under <dir>/content/en/docs/.
    Re-running with the same commit does nothing.
    """
    vdir = dest / source.version
    marker = vdir / "COMMIT"
    fresh = marker.exists() and marker.read_text().strip() == source.commit
    if fresh and (vdir / FEATURE_GATES_DIR).exists():
        return vdir
    vdir.mkdir(parents=True, exist_ok=True)
    if not (vdir / ".git").exists():
        _git(vdir, "init", "-q")
        _git(vdir, "remote", "add", "origin", source.repo)
    patterns = [f"/{DOCS_PREFIX}{s}/" for s in SECTIONS] + [f"/{FEATURE_GATES_DIR}/"]
    _git(vdir, "sparse-checkout", "set", "--no-cone", *patterns)
    _git(vdir, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", source.commit)
    _git(vdir, "checkout", "-q", "--force", source.commit)
    marker.write_text(source.commit + "\n")
    return vdir


def doc_files(vdir: Path) -> list[tuple[str, Path]]:
    """(page_path relative to content/en/docs, absolute path) for in-scope pages, sorted."""
    root = vdir / DOCS_PREFIX
    out = []
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(vdir).as_posix()
        if in_scope(rel):
            out.append((rel[len(DOCS_PREFIX) :], p))
    return out
