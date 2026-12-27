"""Parse a written answer into statements with citation markers, and check them structurally.

The deterministic check runs before any model-based check: it is free, instant and exact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from gatekube.types import Section

CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_ABBREV = re.compile(r"\b(e\.g|i\.e|etc|vs|cf|approx)\.", re.IGNORECASE)
_DOT = "\u2024"  # one-dot leader: stands in for a protected '.'
# (a) sentence end then a capital/backtick/quote; (b) a citation group (maybe + '.') then text
_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z`\"'*])|(?<=\])[.!?]?\s+(?=[A-Z`\"'*])")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_INSUFFICIENT = re.compile(r"^\W*insufficient\W*$", re.IGNORECASE)


@dataclass
class Statement:
    text: str
    cites: list[int] = field(default_factory=list)

    @property
    def plain(self) -> str:
        return re.sub(r"\s+", " ", CITE.sub("", self.text)).strip()


def is_insufficient(text: str) -> bool:
    return bool(_INSUFFICIENT.match(text.strip()))


def _cites(text: str) -> list[int]:
    out: list[int] = []
    for g in CITE.findall(text):
        for n in g.split(","):
            v = int(n.strip())
            if v not in out:
                out.append(v)
    return out


def _lines(answer: str) -> list[str]:
    """Lines with bullets stripped; fenced code is glued to the line before it; a lead-in line
    ending in ':' with no citation is glued to the line after it."""
    lines: list[str] = []
    in_code = False
    for raw in answer.splitlines():
        if raw.strip().startswith("```"):
            in_code = not in_code
            if lines:
                lines[-1] += "\n" + raw
            continue
        if in_code:
            if lines:
                lines[-1] += "\n" + raw
            else:
                lines.append(raw)
            continue
        line = _BULLET.sub("", raw).strip()
        if not line:
            continue
        lines.append(line)
    merged: list[str] = []
    carry = ""
    for line in lines:
        if not _cites(line) and line.rstrip().endswith(":"):
            carry += line + " "
            continue
        merged.append(carry + line)
        carry = ""
    if carry:
        merged.append(carry.strip())
    return merged


def split_statements(answer: str) -> list[Statement]:
    out: list[Statement] = []
    for line in _lines(answer):
        protected = _ABBREV.sub(lambda m: m.group(0)[:-1] + _DOT, line)
        for part in _BOUNDARY.split(protected):
            part = part.replace(_DOT, ".").strip()
            if not re.search(r"\w", CITE.sub("", part)):
                # only markers / punctuation: attach the markers to the previous statement
                if out and _cites(part):
                    out[-1].text += " " + part
                    out[-1].cites += [c for c in _cites(part) if c not in out[-1].cites]
                continue
            out.append(Statement(part, _cites(part)))
    return out


def deterministic_check(
    statements: list[Statement], sections: list[Section], version: str
) -> list[dict]:
    """Problems found without a model: every statement cites; every cited number exists among
    the sections given to the writer; every cited section is from the requested version."""
    if not statements:
        return [{"kind": "empty_answer", "statement": None, "detail": "no statements"}]
    problems: list[dict] = []
    for i, st in enumerate(statements):
        if not st.cites:
            problems.append({"kind": "missing_citation", "statement": i, "detail": st.plain[:200]})
        for n in st.cites:
            if not 1 <= n <= len(sections):
                problems.append(
                    {"kind": "unknown_citation", "statement": i, "detail": f"[{n}] not provided"}
                )
            elif sections[n - 1].version != version:
                problems.append(
                    {
                        "kind": "wrong_version",
                        "statement": i,
                        "detail": f"[{n}] is from {sections[n - 1].version}, asked {version}",
                    }
                )
    return problems
