"""Model-client value types and errors. No provider code here."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Literal, Protocol

Purpose = Literal["demo", "tests"]
Source = Literal["groq", "fake", "recorded"]
PURPOSES: tuple[str, ...] = ("demo", "tests")


@dataclass(frozen=True)
class LLMRequest:
    model: str
    messages: tuple[tuple[str, str], ...]  # ((role, content), ...) — hashable, ordered
    max_tokens: int
    temperature: float = 0.0
    purpose: Purpose = "tests"
    reasoning_effort: str | None = None

    def __post_init__(self):
        if self.purpose not in PURPOSES:
            raise ValueError(f"purpose must be one of {PURPOSES}")

    @classmethod
    def chat(cls, model: str, system: str, user: str, **kw) -> LLMRequest:
        return cls(model=model, messages=(("system", system), ("user", user)), **kw)

    def cache_key(self) -> str:
        """sha256 of everything that changes the reply. Purpose is NOT part of it: a reply
        cached by the tests can be reused by the demo and vice versa."""
        payload = {
            "model": self.model,
            "messages": [list(m) for m in self.messages],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "reasoning_effort": self.reasoning_effort,
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        return hashlib.sha256(raw).hexdigest()

    def estimated_tokens(self) -> int:
        """Upper-ish estimate for queueing: prompt estimate + the completion cap."""
        return sum(estimate_tokens(c) for _, c in self.messages) + self.max_tokens


@dataclass(frozen=True)
class LLMReply:
    text: str
    prompt_tokens: int
    completion_tokens: int
    model: str
    cached: bool = False
    source: Source = "fake"
    headers: dict[str, str] = field(default_factory=dict)  # x-ratelimit-* / retry-after only

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def to_json(self) -> dict:
        return {
            "text": self.text,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "model": self.model,
        }


class LLMClient(Protocol):
    source: Source

    def complete(self, req: LLMRequest) -> LLMReply: ...


class LLMError(RuntimeError):
    """A model call failed for a reason that retrying will not fix (e.g. HTTP 400)."""


class LLMUnavailable(LLMError):
    """The model is down or unknown (5xx after retries, 404, 503)."""


class RateLimited(LLMError):
    """Still rate-limited after bounded retries, or the wait would exceed the limit."""

    def __init__(self, msg: str, retry_after_s: float | None = None):
        super().__init__(msg)
        self.retry_after_s = retry_after_s


class BudgetExhausted(LLMError):
    """Our own daily call budget for (model, purpose) is used up. No call was made."""


class RecordingMissing(LLMError):
    """Recorded mode: no saved reply for this request."""


def estimate_tokens(text: str) -> int:
    """No tokenizer offline: ~3.5 characters per token for English/markdown/code, rounded up.
    Deliberately a slight over-estimate so calls stay under the per-call target."""
    return math.ceil(len(text) / 3.5)


RATE_HEADERS = (
    "retry-after",
    "x-ratelimit-limit-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-requests",
    "x-ratelimit-reset-tokens",
)


def rate_headers(headers) -> dict[str, str]:
    """Keep only rate-limit headers (never auth or cookies)."""
    out = {}
    for k in RATE_HEADERS:
        v = headers.get(k)
        if v is not None:
            out[k] = str(v)
    return out


def parse_duration(v: str | None) -> float | None:
    """Groq reset headers look like '2m59.56s', '7.66s', '120ms'; retry-after is seconds."""
    if v is None:
        return None
    v = v.strip()
    try:
        return float(v)
    except ValueError:
        pass
    import re

    total, matched = 0.0, False
    for num, unit in re.findall(r"([\d.]+)(ms|h|m|s)", v):
        matched = True
        n = float(num)
        total += {"ms": n / 1000, "s": n, "m": n * 60, "h": n * 3600}[unit]
    return total if matched else None
