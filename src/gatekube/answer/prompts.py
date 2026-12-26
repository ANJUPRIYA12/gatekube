"""Build the writer/checker requests inside the per-call token target, and parse the checker.

Budget per call (settings.llm_target_tokens_per_call, ~2,000):
    system prompt + question/statements + section texts + completion cap (max_tokens)
Section texts get whatever is left, shared fairly (short texts keep all of theirs).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from gatekube.answer.citations import Statement
from gatekube.llm.types import LLMRequest, estimate_tokens
from gatekube.settings import Settings
from gatekube.types import Section

REPO_ROOT = Path(__file__).resolve().parents[3]
ELLIPSIS = "…"
CHARS_PER_TOKEN = 3.5


class CheckerParseError(ValueError):
    pass


@lru_cache(maxsize=16)
def _read(path: str) -> str:
    return Path(path).read_text().strip()


def load_prompt(path: str) -> str:
    p = Path(path)
    if not p.is_absolute() and not p.exists():
        p = REPO_ROOT / path
    return _read(str(p))


def _cut(text: str, tokens: int) -> str:
    if estimate_tokens(text) <= tokens:
        return text
    chars = max(0, int(tokens * CHARS_PER_TOKEN) - 1)
    return text[:chars].rstrip() + ELLIPSIS


def fit_texts(texts: list[str], budget_tokens: int) -> list[str]:
    """Water-filling: each text gets an equal share; what short texts don't use is shared by
    the rest. Returns texts whose estimated tokens sum to <= budget."""
    budget = max(0, budget_tokens)
    need = [estimate_tokens(t) for t in texts]
    alloc = [0] * len(texts)
    open_ = [i for i in range(len(texts))]
    while open_ and budget > 0:
        share = budget // len(open_)
        if share == 0:
            break
        done = [i for i in open_ if need[i] <= share]
        if not done:
            for i in open_:
                alloc[i] = share
            budget -= share * len(open_)
            break
        for i in done:
            alloc[i] = need[i]
            budget -= need[i]
        open_ = [i for i in open_ if i not in done]
    return [_cut(t, a) if a > 0 else "" for t, a in zip(texts, alloc, strict=True)]


def _writer_model_params(s: Settings, model: str | None) -> tuple[str, str | None]:
    m = model or s.writer_model
    effort = s.backup_reasoning_effort if m == s.backup_writer_model else s.writer_reasoning_effort
    return m, effort


def build_writer_request(
    s: Settings,
    question: str,
    version: str,
    sections: list[Section],
    purpose: str = "tests",
    model: str | None = None,
) -> LLMRequest:
    system = load_prompt(s.writer_prompt_path)
    head = f"Kubernetes version: {version}\nQuestion: {question.strip()}\n\nSections:\n"
    labels = [f"[{i}] ({sec.version}) {sec.url}\n" for i, sec in enumerate(sections, start=1)]
    fixed = estimate_tokens(system) + estimate_tokens(head) + sum(map(estimate_tokens, labels))
    fixed += 16  # chat-format overhead per message, roughly
    budget = s.llm_target_tokens_per_call - s.writer_max_tokens - fixed
    bodies = fit_texts([sec.text for sec in sections], budget)
    user = head + "\n".join(lab + body + "\n" for lab, body in zip(labels, bodies, strict=True))
    m, effort = _writer_model_params(s, model)
    return LLMRequest.chat(
        m,
        system,
        user.rstrip() + "\n",
        max_tokens=s.writer_max_tokens,
        temperature=s.writer_temperature,
        purpose=purpose,  # type: ignore[arg-type]
        reasoning_effort=effort,
    )


def build_checker_request(
    s: Settings,
    version: str,
    statements: list[Statement],
    sections: list[Section],
    purpose: str = "tests",
) -> LLMRequest:
    system = load_prompt(s.checker_prompt_path)
    cited = sorted({n for st in statements for n in st.cites if 1 <= n <= len(sections)})
    lines = [f"Kubernetes version: {version}", "", "Statements:"]
    for i, st in enumerate(statements):
        lines.append(f"{i}. {st.plain} (cites {', '.join(f'[{n}]' for n in st.cites)})")
    head = "\n".join(lines) + "\n\nSections:\n"
    labels = [f"[{n}]\n" for n in cited]
    fixed = estimate_tokens(system) + estimate_tokens(head) + sum(map(estimate_tokens, labels))
    fixed += 16
    budget = s.llm_target_tokens_per_call - s.checker_max_tokens - fixed
    bodies = fit_texts([sections[n - 1].text for n in cited], budget)
    user = head + "\n".join(lab + body + "\n" for lab, body in zip(labels, bodies, strict=True))
    return LLMRequest.chat(
        s.checker_model,
        system,
        user.rstrip() + "\n",
        max_tokens=s.checker_max_tokens,
        temperature=s.checker_temperature,
        purpose=purpose,  # type: ignore[arg-type]
        reasoning_effort=s.checker_reasoning_effort,
    )


def parse_checker(text: str, n_statements: int) -> list[dict]:
    """Strict: one boolean verdict per statement index 0..n-1, else CheckerParseError."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise CheckerParseError("checker reply has no JSON object")
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise CheckerParseError(f"checker reply is not valid JSON: {e.msg}") from None
    items = data.get("statements") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise CheckerParseError("checker JSON has no 'statements' list")
    by_i: dict[int, dict] = {}
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("supported"), bool):
            raise CheckerParseError("each statement needs a boolean 'supported'")
        try:
            i = int(it.get("i"))
        except (TypeError, ValueError):
            raise CheckerParseError("each statement needs an integer 'i'") from None
        by_i[i] = {"i": i, "supported": it["supported"], "reason": str(it.get("reason", ""))}
    missing = [i for i in range(n_statements) if i not in by_i]
    if missing:
        raise CheckerParseError(f"checker skipped statements {missing}")
    return [by_i[i] for i in range(n_statements)]
