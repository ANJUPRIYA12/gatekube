"""Per-model request/token queue: waits (up to a bound) instead of failing.

Two sources of truth, the stricter wins:
1. Our own sliding 60-second window of requests and tokens (settings: 10 rpm, 8,000 tpm).
2. What the provider last told us in x-ratelimit-* / retry-after headers.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from gatekube.llm.types import RateLimited, parse_duration

WINDOW_S = 60.0


@dataclass
class _ModelState:
    window: deque = field(default_factory=deque)  # entries: [timestamp, tokens]
    blocked_until: float = 0.0  # retry-after / remaining-requests == 0
    tokens_remaining: int | None = None
    tokens_reset_at: float = 0.0


class RateLimiter:
    def __init__(
        self,
        rpm: int,
        tpm: int,
        max_wait_s: float = 90.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.rpm, self.tpm, self.max_wait_s = rpm, tpm, max_wait_s
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._models: dict[str, _ModelState] = {}

    def _state(self, model: str) -> _ModelState:
        return self._models.setdefault(model, _ModelState())

    def _wait_needed(self, st: _ModelState, tokens: int, now: float) -> float:
        while st.window and st.window[0][0] <= now - WINDOW_S:
            st.window.popleft()
        waits = [st.blocked_until - now]
        if len(st.window) >= self.rpm:
            waits.append(st.window[len(st.window) - self.rpm][0] + WINDOW_S - now)
        used = sum(e[1] for e in st.window)
        if used + tokens > self.tpm:
            # wait until enough old entries leave the window
            free = self.tpm - tokens
            for ts, t in st.window:
                used -= t
                if used <= free:
                    waits.append(ts + WINDOW_S - now)
                    break
        if st.tokens_remaining is not None and now < st.tokens_reset_at:
            if st.tokens_remaining < tokens:
                waits.append(st.tokens_reset_at - now)
        return max(0.0, *waits)

    def acquire(self, model: str, tokens: int) -> list:
        """Block until a call of ~`tokens` may start; returns a ticket for record()."""
        if tokens > self.tpm:
            raise RateLimited(f"one call of ~{tokens} tokens exceeds {self.tpm} tokens/minute")
        while True:
            with self._lock:
                st = self._state(model)
                now = self._clock()
                wait = self._wait_needed(st, tokens, now)
                if wait <= 0:
                    entry = [now, tokens]
                    st.window.append(entry)
                    if st.tokens_remaining is not None and now < st.tokens_reset_at:
                        st.tokens_remaining -= tokens
                    return entry
            if wait > self.max_wait_s:
                raise RateLimited(
                    f"{model}: would wait {wait:.1f}s (> {self.max_wait_s:.0f}s)",
                    retry_after_s=wait,
                )
            self._sleep(wait)

    def record(self, model: str, ticket: list, actual_tokens: int) -> None:
        """Replace the estimate with the real token count once the reply is in."""
        with self._lock:
            ticket[1] = actual_tokens

    def block(self, model: str, seconds: float) -> None:
        """Provider said retry-after: nobody calls this model until then."""
        with self._lock:
            st = self._state(model)
            st.blocked_until = max(st.blocked_until, self._clock() + max(0.0, seconds))

    def update_from_headers(self, model: str, headers: dict[str, str]) -> None:
        now = self._clock()
        with self._lock:
            st = self._state(model)
            rem_t = headers.get("x-ratelimit-remaining-tokens")
            reset_t = parse_duration(headers.get("x-ratelimit-reset-tokens"))
            if rem_t is not None and reset_t is not None:
                try:
                    st.tokens_remaining = int(float(rem_t))
                    st.tokens_reset_at = now + reset_t
                except ValueError:
                    pass
            rem_r = headers.get("x-ratelimit-remaining-requests")
            reset_r = parse_duration(headers.get("x-ratelimit-reset-requests"))
            if rem_r is not None and reset_r is not None:
                try:
                    if int(float(rem_r)) <= 0:
                        st.blocked_until = max(st.blocked_until, now + reset_r)
                except ValueError:
                    pass
