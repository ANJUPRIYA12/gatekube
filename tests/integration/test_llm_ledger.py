import pytest

from gatekube.llm.ledger import PgBudgetLedger, PgReplyCache, migrate_llm
from tests.llm.ledger_cases import check_budget, check_cache

pytestmark = pytest.mark.integration


def test_pg_budget(store):
    migrate_llm(store.conn)
    migrate_llm(store.conn)  # idempotent
    check_budget(lambda **kw: PgBudgetLedger(store.conn, **kw))


def test_pg_budget_survives_new_instance(store):
    migrate_llm(store.conn)
    a = PgBudgetLedger(store.conn, limits={"demo": 1, "tests": 1})
    a.consume("w", "demo")
    b = PgBudgetLedger(store.conn, limits={"demo": 1, "tests": 1})
    assert b.remaining("w", "demo") == 0


def test_pg_cache(store):
    migrate_llm(store.conn)
    check_cache(lambda: PgReplyCache(store.conn))


def test_pg_budget_concurrent_never_overspends(store):
    import threading

    import psycopg

    from tests.integration.conftest import BASE_URL

    migrate_llm(store.conn)
    ok, errs = [], []

    def worker():
        conn = psycopg.connect(BASE_URL, autocommit=True,
                               options=f"-c search_path={store.schema},public")
        led = PgBudgetLedger(conn, limits={"demo": 5, "tests": 1})
        for _ in range(4):
            try:
                led.consume("w", "demo")
                ok.append(1)
            except Exception as e:  # BudgetExhausted
                errs.append(e)
        conn.close()

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(ok) == 5 and len(errs) == 11
