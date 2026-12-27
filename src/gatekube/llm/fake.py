"""Deterministic stand-in for the real models: lets everything build and run with no key.

It reads the prompts built by gatekube.answer.prompts and answers by word overlap.
Its output is NOT a quality signal and must never be reported as one (source="fake").
"""

from __future__ import annotations

import json
import re

from gatekube.llm.types import LLMReply, LLMRequest, estimate_tokens

STOP = frozenset(
    "the a an and or of to in on for with is are be by it this that how what do does can i my "
    "you your from as at which when where why who use using kubernetes k8s docs set get".split()
)
_WORD = re.compile(r"[a-z0-9][a-z0-9_.-]*[a-z0-9]|[a-z0-9]")
_SECTION = re.compile(r"^\[(\d+)\][^\n]*\n(.*?)(?=^\[\d+\]|\Z)", re.MULTILINE | re.DOTALL)
_STATEMENT = re.compile(r"^(\d+)\. (.*) \(cites ([^)]*)\)$", re.MULTILINE)
_MDLINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z`])")


def words(text: str) -> set[str]:
    return {w.strip(".-_") for w in _WORD.findall(text.lower())} - STOP - {""}


def _overlap(query: set[str], text: str) -> float:
    return len(query & words(text)) / len(query) if query else 0.0


def _sections(user: str) -> dict[int, str]:
    part = user.split("Sections:\n", 1)[1] if "Sections:\n" in user else ""
    return {int(n): body.strip() for n, body in _SECTION.findall(part)}


def _clean(text: str) -> str:
    text = _MDLINK.sub(r"\1", text)
    text = re.sub(r"\{\{[^}]*\}\}", "", text)
    text = re.sub(r"\[(\d+)\]", r"(\1)", text)  # never fake a citation marker
    return re.sub(r"\s+", " ", text).strip()


class FakeLLMClient:
    source = "fake"

    def __init__(self, relevance: float = 0.34):
        self.relevance = relevance

    def complete(self, req: LLMRequest) -> LLMReply:
        user = req.messages[-1][1]
        text = self._check(user) if "\nStatements:\n" in user else self._write(user)
        return LLMReply(
            text=text,
            prompt_tokens=sum(estimate_tokens(c) for _, c in req.messages),
            completion_tokens=estimate_tokens(text),
            model=req.model,
            cached=False,
            source="fake",
        )

    def _write(self, user: str) -> str:
        version = re.search(r"Kubernetes version: (\S+)", user)
        question = re.search(r"Question: (.*)", user)
        q = words(question.group(1) if question else "")
        secs = _sections(user)
        scored = sorted(((_overlap(q, b), n) for n, b in secs.items()), key=lambda p: (-p[0], p[1]))
        picked = [n for sc, n in scored if sc >= self.relevance][:2]
        if not picked:
            return "INSUFFICIENT"
        out = []
        for k, n in enumerate(picked):
            body = secs[n].split("\n\n", 1)[-1]  # drop the "Title > Heading" line
            sents = [_clean(s) for s in _SENT.split(body) if _clean(s)]
            best = max(sents, key=lambda s: (_overlap(q, s), -len(s)), default="")
            best = best.rstrip(" .:;")
            if not best:
                continue
            lead = (
                f"In Kubernetes {version.group(1) if version else 'this version'}, "
                if k == 0
                else ""
            )
            out.append(f"{lead}{best} [{n}].")
        return " ".join(out) if out else "INSUFFICIENT"

    def _check(self, user: str) -> str:
        secs = _sections(user)
        verdicts = []
        for i, stmt, cites in _STATEMENT.findall(user):
            nums = [int(x) for x in re.findall(r"\d+", cites)]
            cited = " ".join(secs.get(n, "") for n in nums)
            ok = bool(cited) and _overlap(words(stmt), cited) >= 0.5
            verdicts.append(
                {"i": int(i), "supported": ok, "reason": "word overlap" if ok else "not found"}
            )
        return json.dumps({"statements": verdicts})
