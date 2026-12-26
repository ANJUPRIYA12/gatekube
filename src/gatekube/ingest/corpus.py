"""Load all sections for a fetched version."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from fnmatch import fnmatchcase
from pathlib import Path

import yaml

from gatekube.ingest.chunk import VersionContext, chunk_page
from gatekube.ingest.sources import FEATURE_GATES_DIR, doc_files
from gatekube.types import Section


def load_feature_gates(vdir: Path) -> dict[str, list[dict]]:
    gates = {}
    for p in sorted((vdir / FEATURE_GATES_DIR).glob("*.md")):
        text = p.read_text(encoding="utf-8")
        if text.startswith("---"):
            meta = yaml.safe_load(text.split("\n---", 1)[0][3:]) or {}
            gates[str(meta.get("title", p.stem))] = meta.get("stages") or []
    return gates


def page_filter(globs: Iterable[str]) -> Callable[[str], bool] | None:
    """Keep only page paths matching one of `globs` (INDEX_PAGE_GLOBS); None = keep all."""
    pats = tuple(globs)
    if not pats:
        return None
    return lambda page_path: any(fnmatchcase(page_path, p) for p in pats)


def select_versions(all_versions: Iterable[str], wanted: Iterable[str]) -> list[str]:
    allv, want = list(all_versions), list(wanted)
    unknown = [v for v in want if v not in allv]
    if unknown:
        raise ValueError(f"unknown versions {unknown}; known: {allv}")
    return [v for v in allv if v in want] if want else allv


def version_sections(
    vdir: Path, version: str, keep: Callable[[str], bool] | None = None
) -> list[Section]:
    ctx = VersionContext(version=version, feature_gates=load_feature_gates(vdir))
    out: list[Section] = []
    for page_path, path in doc_files(vdir):
        if keep is not None and not keep(page_path):
            continue
        out.extend(chunk_page(path.read_text(encoding="utf-8"), ctx, page_path))
    return out
