import os
import uuid

import psycopg
import pytest

from gatekube.db.store import Store

BASE_URL = os.environ.get("DATABASE_URL", "postgresql://gatekube:gatekube@localhost:5432/gatekube")


@pytest.fixture
def store():
    """A Store on a fresh, throwaway schema."""
    schema = "t_" + uuid.uuid4().hex[:10]
    with psycopg.connect(BASE_URL, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {schema}")
    s = Store(BASE_URL, schema=schema)
    s.migrate()
    yield s
    s.close()
    with psycopg.connect(BASE_URL, autocommit=True) as c:
        c.execute(f"DROP SCHEMA {schema} CASCADE")
