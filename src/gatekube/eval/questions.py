"""Load the test questions (docs/contracts.md section 1)."""

from __future__ import annotations

from pathlib import Path

import yaml

KINDS = {"ordinary", "version_diff", "unanswerable"}
SPLITS = {"dev", "holdout"}


def load_questions(path: str | Path = "eval/questions") -> list[dict]:
    p = Path(path)
    files = sorted(p.glob("*.yaml")) if p.is_dir() else [p]
    out: list[dict] = []
    for f in files:
        out.extend(yaml.safe_load(f.read_text()) or [])
    ids = [q["id"] for q in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate question ids")
    for q in out:
        if q["kind"] not in KINDS or q.get("split", "dev") not in SPLITS:
            raise ValueError(f"{q['id']}: bad kind/split")
        if q["kind"] == "unanswerable" and q["expected"]:
            raise ValueError(f"{q['id']}: unanswerable question with expected sections")
        if q["kind"] != "unanswerable" and not q["expected"]:
            raise ValueError(f"{q['id']}: answerable question without expected sections")
    return sorted(out, key=lambda q: q["id"])
