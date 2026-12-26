from gatekube.llm.ledger import MemoryBudgetLedger, MemoryReplyCache, utc_today
from tests.llm.ledger_cases import check_budget, check_cache


def test_memory_budget():
    check_budget(lambda **kw: MemoryBudgetLedger(**kw))


def test_memory_cache():
    check_cache(MemoryReplyCache)


def test_utc_today_is_a_date():
    assert utc_today().isoformat()[:2] == "20"
