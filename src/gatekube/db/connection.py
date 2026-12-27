"""One psycopg connection per thread, behind a connection-like object.

The API serves requests from a thread pool. A single shared connection breaks under parallel
requests (transactions and `SET LOCAL` interleave), so each thread lazily opens its own
autocommit connection. Concurrency is bounded elsewhere (api.py), which bounds connections.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

import psycopg


class ThreadLocalConnection:
    def __init__(self, factory: Callable[[], psycopg.Connection]):
        self._factory = factory
        self._local = threading.local()
        self._all: list[psycopg.Connection] = []
        self._lock = threading.Lock()

    def get(self) -> psycopg.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None or conn.closed:
            conn = self._factory()
            self._local.conn = conn
            with self._lock:
                self._all = [c for c in self._all if not c.closed]  # drop dead ones
                self._all.append(conn)
        return conn

    # the subset of the psycopg.Connection API the code base uses
    def cursor(self, *a, **kw):
        return self.get().cursor(*a, **kw)

    def transaction(self, *a, **kw):
        return self.get().transaction(*a, **kw)

    def execute(self, *a, **kw):
        return self.get().execute(*a, **kw)

    @property
    def closed(self) -> bool:
        return False

    @property
    def open_connections(self) -> int:
        with self._lock:
            return sum(1 for c in self._all if not c.closed)

    def close(self) -> None:
        with self._lock:
            for c in self._all:
                c.close()
            self._all.clear()
        self._local = threading.local()
