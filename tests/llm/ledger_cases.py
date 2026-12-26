"""Shared behaviour checks run against both the in-memory and the Postgres implementations."""

from datetime import date

import pytest

from gatekube.llm.types import BudgetExhausted, LLMReply


def check_budget(make):
    day = {"d": date(2026, 12, 26)}
    ledger = make(limits={"demo": 2, "tests": 3}, today=lambda: day["d"])
    ledger.consume("w", "demo")
    ledger.consume("w", "demo")
    with pytest.raises(BudgetExhausted):
        ledger.consume("w", "demo")
    assert ledger.used("w", "demo") == 2  # the refused call is not counted
    # other purpose and other model have their own counters
    ledger.consume("w", "tests")
    ledger.consume("c", "demo")
    assert ledger.remaining("w", "tests") == 2
    # new UTC day resets
    day["d"] = date(2026, 12, 27)
    assert ledger.remaining("w", "demo") == 2
    ledger.consume("w", "demo")


def check_cache(make):
    cache = make()
    assert cache.get("k") is None
    cache.put("k", LLMReply("hi", 10, 2, "m", source="groq"))
    got = cache.get("k")
    assert got.text == "hi" and got.prompt_tokens == 10 and got.cached is True
    assert got.source == "groq"
    cache.put("k", LLMReply("hi2", 1, 1, "m", source="groq"))  # idempotent overwrite ok
    assert cache.get("k").text in ("hi", "hi2")
