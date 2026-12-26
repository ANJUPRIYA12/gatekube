"""Load all sections for a fetched version."""

from __future__ import annotations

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


def version_sections(vdir: Path, version: str) -> list[Section]:
    ctx = VersionContext(version=version, feature_gates=load_feature_gates(vdir))
    out: list[Section] = []
    for page_path, path in doc_files(vdir):
        out.extend(chunk_page(path.read_text(encoding="utf-8"), ctx, page_path))
    return out
