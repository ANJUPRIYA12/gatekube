"""Groq chat completions over its OpenAI-compatible HTTP API (httpx, no SDK).

Never logs, prints or puts the API key into an exception: the key only exists inside the
Authorization header built per request, and every provider-supplied text is scrubbed.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import httpx
from pydantic import SecretStr

from gatekube.llm.limiter import RateLimiter
from gatekube.llm.types import (
    LLMError,
    LLMReply,
    LLMRequest,
    LLMUnavailable,
    RateLimited,
    parse_duration,
    rate_headers,
)

log = logging.getLogger(__name__)


class GroqClient:
    source = "groq"

    def __init__(
        self,
        api_key: SecretStr,
        base_url: str = "https://api.groq.com/openai/v1",
        timeout_s: float = 60.0,
        max_retries: int = 3,
        max_wait_s: float = 90.0,
        limiter: RateLimiter | None = None,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not isinstance(api_key, SecretStr):
            raise TypeError("api_key must be a pydantic SecretStr")
        self._key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_retries, self.max_wait_s = max_retries, max_wait_s
        self.limiter = limiter
        self._http = http or httpx.Client(timeout=timeout_s)
        self._sleep = sleep

    def __repr__(self) -> str:
        return f"GroqClient(base_url={self.base_url!r}, api_key=**********)"

    __str__ = __repr__

    def _scrub(self, text: str) -> str:
        secret = self._key.get_secret_value()
        if secret:
            text = text.replace(secret, "**********")
        return text[:500]

    @staticmethod
    def body(req: LLMRequest) -> dict:
        b: dict = {
            "model": req.model,
            "messages": [{"role": r, "content": c} for r, c in req.messages],
            "max_completion_tokens": req.max_tokens,
            "temperature": req.temperature,
        }
        if req.reasoning_effort:
            b["reasoning_effort"] = req.reasoning_effort
        if req.model.startswith("openai/gpt-oss"):
            # Reasoning still happens (and costs tokens) but is not sent back to us.
            b["include_reasoning"] = False
        return b

    def complete(self, req: LLMRequest) -> LLMReply:
        ticket = self.limiter.acquire(req.model, req.estimated_tokens()) if self.limiter else None
        headers = {"Authorization": f"Bearer {self._key.get_secret_value()}"}
        url = f"{self.base_url}/chat/completions"
        last = ""
        for attempt in range(self.max_retries + 1):
            final = attempt == self.max_retries
            resp, err = None, None
            try:
                resp = self._http.post(url, json=self.body(req), headers=headers)
            except httpx.HTTPError as e:
                err = type(e).__name__  # keep only the type: no message, no chained context
            if resp is None:
                last = f"network error ({err})"
                log.warning("groq %s attempt %d: %s", req.model, attempt + 1, last)
                if final:
                    raise LLMUnavailable(f"{req.model}: {last}")
                self._sleep(min(2.0**attempt, self.max_wait_s))
                continue

            rh = rate_headers(resp.headers)
            if self.limiter:
                self.limiter.update_from_headers(req.model, rh)
            status = resp.status_code
            log.info("groq %s attempt %d -> HTTP %d", req.model, attempt + 1, status)

            if status == 429:
                wait = parse_duration(rh.get("retry-after"))
                wait = float(2**attempt) if wait is None else wait
                if self.limiter:
                    self.limiter.block(req.model, wait)
                if wait > self.max_wait_s or final:
                    raise RateLimited(
                        f"{req.model}: rate limited (retry-after {wait:.0f}s)", retry_after_s=wait
                    ) from None
                self._sleep(wait)
                continue
            if status >= 500:
                last = f"HTTP {status}: {self._scrub(resp.text)}"
                if final:
                    raise LLMUnavailable(f"{req.model}: {last}") from None
                self._sleep(min(2.0**attempt, self.max_wait_s))
                continue
            if status == 404:
                raise LLMUnavailable(f"{req.model}: HTTP 404 {self._scrub(resp.text)}") from None
            if status >= 400:
                raise LLMError(f"{req.model}: HTTP {status} {self._scrub(resp.text)}") from None

            data = resp.json()
            usage = data.get("usage") or {}
            text = (data["choices"][0].get("message") or {}).get("content") or ""
            reply = LLMReply(
                text=text,
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                model=data.get("model", req.model),
                cached=False,
                source="groq",
                headers=rh,
            )
            if self.limiter and ticket is not None:
                self.limiter.record(req.model, ticket, reply.total_tokens)
            return reply
        raise LLMUnavailable(f"{req.model}: {last or 'failed'}")  # pragma: no cover
