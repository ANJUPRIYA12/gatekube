"""Daily call budget per (model, purpose) and the reply cache. Memory and Postgres versions.

The day boundary is UTC midnight (Groq's daily limits are not documented as local-time based;
UTC keeps every machine in agreement).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime
from importlib import resources
from typing import Protocol

from gatekube.llm.types import BudgetExhausted, LLMReply


def utc_today() -> date:
    return datetime.now(UTC).date()


def migrate_llm(conn) -> None:
    sql = resources.files("gatekube.db").joinpath("llm.sql").read_text()
    with conn.transaction():
        conn.execute(sql)


class BudgetLedger(Protocol):
    def consume(self, model: str, purpose: str) -> int: ...
    def used(self, model: str, purpose: str) -> int: ...
    def remaining(self, model: str, purpose: str) -> int: ...


class ReplyCache(Protocol):
    def get(self, key: str) -> LLMReply | None: ...
    def put(self, key: str, reply: LLMReply) -> None: ...


def _limit(limits: dict[str, int], purpose: str) -> int:
    if purpose not in limits:
        raise ValueError(f"no budget for purpose {purpose!r}")
    return limits[purpose]


class MemoryBudgetLedger:
    def __init__(self, limits: dict[str, int], today: Callable[[], date] = utc_today):
        self.limits, self.today = limits, today
        self._used: dict[tuple, int] = {}
        self._lock = threading.Lock()

    def consume(self, model: str, purpose: str) -> int:
        lim = _limit(self.limits, purpose)
        key = (self.today(), model, purpose)
        with self._lock:
            n = self._used.get(key, 0)
            if n >= lim:
                raise BudgetExhausted(f"daily {purpose} budget for {model} used ({n}/{lim})")
            self._used[key] = n + 1
            return n + 1

    def used(self, model: str, purpose: str) -> int:
        return self._used.get((self.today(), model, purpose), 0)

    def remaining(self, model: str, purpose: str) -> int:
        return max(0, _limit(self.limits, purpose) - self.used(model, purpose))


class PgBudgetLedger:
    """Atomic: a single INSERT .. ON CONFLICT .. WHERE used < limit, so concurrent workers
    (API replicas, eval runs) can never spend more than the limit together."""

    def __init__(self, conn, limits: dict[str, int], today: Callable[[], date] = utc_today):
        self.conn, self.limits, self.today = conn, limits, today

    def consume(self, model: str, purpose: str) -> int:
        lim = _limit(self.limits, purpose)
        if lim <= 0:
            raise BudgetExhausted(f"daily {purpose} budget for {model} is 0")
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO llm_budget (day, model, purpose, used) VALUES (%s, %s, %s, 1) "
                "ON CONFLICT (day, model, purpose) DO UPDATE SET used = llm_budget.used + 1 "
                "WHERE llm_budget.used < %s RETURNING used",
                (self.today(), model, purpose, lim),
            )
            row = cur.fetchone()
        if row is None:
            raise BudgetExhausted(f"daily {purpose} budget for {model} used ({lim}/{lim})")
        return row[0]

    def used(self, model: str, purpose: str) -> int:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT used FROM llm_budget WHERE day = %s AND model = %s AND purpose = %s",
                (self.today(), model, purpose),
            )
            row = cur.fetchone()
        return row[0] if row else 0

    def remaining(self, model: str, purpose: str) -> int:
        return max(0, _limit(self.limits, purpose) - self.used(model, purpose))


def _reply_from(data: dict, source: str) -> LLMReply:
    return LLMReply(
        text=data["text"],
        prompt_tokens=int(data["prompt_tokens"]),
        completion_tokens=int(data["completion_tokens"]),
        model=data["model"],
        cached=True,
        source=source,  # type: ignore[arg-type]
    )


class MemoryReplyCache:
    def __init__(self):
        self._d: dict[str, tuple[dict, str]] = {}

    def get(self, key: str) -> LLMReply | None:
        v = self._d.get(key)
        return _reply_from(*v) if v else None

    def put(self, key: str, reply: LLMReply) -> None:
        self._d[key] = (reply.to_json(), reply.source)


class PgReplyCache:
    def __init__(self, conn):
        self.conn = conn

    def get(self, key: str) -> LLMReply | None:
        with self.conn.cursor() as cur:
            cur.execute("SELECT reply, source FROM llm_cache WHERE key = %s", (key,))
            row = cur.fetchone()
        if not row:
            return None
        data = row[0] if isinstance(row[0], dict) else json.loads(row[0])
        return _reply_from(data, row[1])

    def put(self, key: str, reply: LLMReply) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO llm_cache (key, model, reply, source) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (key) DO NOTHING",
                (key, reply.model, json.dumps(reply.to_json()), reply.source),
            )
