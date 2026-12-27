"""Postgres storage for sections (content-addressed) and per-version references."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from importlib import resources

import psycopg
from pgvector.psycopg import register_vector

from gatekube.db.connection import ThreadLocalConnection
from gatekube.ingest.fingerprint import fingerprint
from gatekube.types import Section

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class SyncStats:
    new_texts: int
    reused_texts: int
    refs_added: int
    refs_removed: int


def _ref_row(s: Section, h: str) -> tuple:
    return (s.version, s.page_path, s.anchor, s.part, s.page_title, list(s.heading_path), s.url, h)


class Store:
    def __init__(self, conninfo: str, schema: str = "public", dim: int = 384):
        if not _IDENT.match(schema):
            raise ValueError("bad schema name")
        self.schema, self.dim = schema, dim
        # autocommit: reads never open a hidden transaction; multi-statement writes use
        # explicit `with conn.transaction()` blocks, which then commit for real.
        # One connection per thread (see db/connection.py) so the API's thread pool is safe.
        self.conn = ThreadLocalConnection(lambda: self._connect(conninfo, schema))

    @staticmethod
    def _connect(conninfo: str, schema: str) -> psycopg.Connection:
        conn = psycopg.connect(conninfo, autocommit=True, options=f"-c search_path={schema},public")
        try:
            register_vector(conn)
        except psycopg.ProgrammingError:
            pass  # extension not created yet; migrate() registers it
        return conn

    def close(self) -> None:
        self.conn.close()

    def migrate(self) -> None:
        sql = resources.files("gatekube.db").joinpath("schema.sql").read_text()
        with self.conn.transaction():
            self.conn.execute(sql.replace("{dim}", str(int(self.dim))))
        register_vector(self.conn.get())

    # ---------- writes ----------

    def sync_version(self, version: str, sections: list[Section]) -> SyncStats:
        """Make the stored refs for `version` equal `sections`. Idempotent."""
        return self._sync(version, sections, page_path=None)

    def replace_page(self, version: str, page_path: str, sections: list[Section]) -> SyncStats:
        """Make the stored refs of one page equal `sections` ([] deletes the page). Idempotent.

        Used by the update consumer; touches no other page.
        """
        return self._sync(version, sections, page_path=page_path)

    def _sync(self, version: str, sections: list[Section], page_path: str | None) -> SyncStats:
        desired: dict[tuple, tuple] = {}
        texts: dict[str, str] = {}
        for s in sections:
            if s.version != version:
                raise ValueError(f"section for {s.version} passed to sync of {version}")
            if page_path is not None and s.page_path != page_path:
                raise ValueError(f"section of {s.page_path} passed to replace of {page_path}")
            h = fingerprint(s.text)
            texts[h] = s.text
            desired[(s.page_path, s.anchor, s.part)] = _ref_row(s, h)

        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute("SELECT hash FROM sections WHERE hash = ANY(%s)", (list(texts),))
            existing_hashes = {r[0] for r in cur.fetchall()}
            new = [(h, t) for h, t in texts.items() if h not in existing_hashes]
            if new:
                cur.executemany(
                    "INSERT INTO sections (hash, text) VALUES (%s, %s) ON CONFLICT DO NOTHING", new
                )

            q = (
                "SELECT version, page_path, anchor, part, page_title, heading_path, url, hash "
                "FROM section_refs WHERE version = %s"
            )
            params: tuple = (version,)
            if page_path is not None:
                q += " AND page_path = %s"
                params = (version, page_path)
            cur.execute(q, params)
            current = {
                (r[1], r[2], r[3]): tuple(r[:5]) + (list(r[5]),) + tuple(r[6:])
                for r in cur.fetchall()
            }

            to_remove = [k for k, row in current.items() if desired.get(k) != row]
            to_add = [row for k, row in desired.items() if current.get(k) != row]
            if to_remove:
                cur.executemany(
                    "DELETE FROM section_refs WHERE version = %s AND page_path = %s "
                    "AND anchor = %s AND part = %s",
                    [(version, *k) for k in to_remove],
                )
            if to_add:
                cur.executemany(
                    "INSERT INTO section_refs (version, page_path, anchor, part, page_title, "
                    "heading_path, url, hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    to_add,
                )

        return SyncStats(
            new_texts=len(new),
            reused_texts=len(texts) - len(new),
            refs_added=len(to_add),
            refs_removed=len(to_remove),
        )

    def hashes_missing_embeddings(self, limit: int | None = None) -> list[tuple[str, str]]:
        q = "SELECT hash, text FROM sections WHERE embedding IS NULL ORDER BY created_at, hash"
        if limit:
            q += f" LIMIT {int(limit)}"
        with self.conn.cursor() as cur:
            cur.execute(q)
            return [(r[0], r[1]) for r in cur.fetchall()]

    def set_embeddings(self, rows: list[tuple[str, list[float]]]) -> None:
        import numpy as np

        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.executemany(
                "UPDATE sections SET embedding = %s WHERE hash = %s",
                [(np.asarray(v, dtype=np.float32), h) for h, v in rows],
            )

    def prune_orphans(self) -> int:
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(
                "DELETE FROM sections s WHERE NOT EXISTS "
                "(SELECT 1 FROM section_refs r WHERE r.hash = s.hash)"
            )
            return cur.rowcount

    # ---------- page updates (Kafka consumer / poller) ----------

    def transaction(self):
        return self.conn.transaction()

    def lock_page(self, version: str, page_path: str) -> None:
        """Transaction-scoped lock so two consumers never interleave on one page."""
        self.conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{version}:{page_path}",)
        )

    def is_processed(self, message_id: str) -> bool:
        cur = self.conn.execute(
            "SELECT 1 FROM processed_updates WHERE message_id = %s", (message_id,)
        )
        return cur.fetchone() is not None

    def mark_processed(
        self, message_id: str, version: str, page_path: str, content_hash: str, outcome: str
    ) -> None:
        self.conn.execute(
            "INSERT INTO processed_updates (message_id, version, page_path, content_hash, outcome) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (message_id) DO NOTHING",
            (message_id, version, page_path, content_hash, outcome),
        )

    def page_state(self, version: str, page_path: str) -> datetime | None:
        cur = self.conn.execute(
            "SELECT polled_at FROM page_state WHERE version = %s AND page_path = %s",
            (version, page_path),
        )
        row = cur.fetchone()
        return row[0] if row else None

    def set_page_state(
        self, version: str, page_path: str, to_commit: str, polled_at: datetime
    ) -> None:
        self.conn.execute(
            "INSERT INTO page_state (version, page_path, to_commit, polled_at) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (version, page_path) DO UPDATE "
            "SET to_commit = EXCLUDED.to_commit, polled_at = EXCLUDED.polled_at",
            (version, page_path, to_commit, polled_at),
        )

    def poller_head(self, version: str) -> str | None:
        cur = self.conn.execute(
            "SELECT head_commit FROM poller_state WHERE version = %s", (version,)
        )
        row = cur.fetchone()
        return row[0] if row else None

    def set_poller_head(self, version: str, commit: str) -> None:
        self.conn.execute(
            "INSERT INTO poller_state (version, head_commit) VALUES (%s, %s) "
            "ON CONFLICT (version) DO UPDATE SET head_commit = EXCLUDED.head_commit, "
            "updated_at = now()",
            (version, commit),
        )

    # ---------- reads ----------

    _COLS = "r.version, r.page_path, r.page_title, r.heading_path, r.anchor, r.part, s.text, r.url"

    @staticmethod
    def row_to_section(r) -> Section:
        return Section(
            version=r[0],
            page_path=r[1],
            page_title=r[2],
            heading_path=tuple(r[3]),
            anchor=r[4],
            part=r[5],
            text=r[6],
            url=r[7],
        )

    def refs(self, version: str) -> set[tuple[str, str, int]]:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT page_path, anchor, part FROM section_refs WHERE version = %s", (version,)
            )
            return {tuple(r) for r in cur.fetchall()}

    def sections(self, version: str) -> list[Section]:
        with self.conn.cursor() as cur:
            cur.execute(
                f"SELECT {self._COLS} FROM section_refs r JOIN sections s USING (hash) "
                "WHERE r.version = %s ORDER BY r.page_path, r.anchor, r.part",
                (version,),
            )
            return [self.row_to_section(r) for r in cur.fetchall()]

    def section_by_ref(self, version: str, page_path: str, anchor: str) -> list[Section]:
        with self.conn.cursor() as cur:
            cur.execute(
                f"SELECT {self._COLS} FROM section_refs r JOIN sections s USING (hash) "
                "WHERE r.version = %s AND r.page_path = %s AND r.anchor = %s "
                "ORDER BY r.part",
                (version, page_path, anchor),
            )
            return [self.row_to_section(r) for r in cur.fetchall()]

    def counts(self) -> dict:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT version, count(*), count(DISTINCT hash) FROM section_refs "
                "GROUP BY version ORDER BY version DESC"
            )
            per = {r[0]: {"refs": r[1], "distinct_texts": r[2]} for r in cur.fetchall()}
            cur.execute("SELECT count(*), count(embedding) FROM sections")
            total, embedded = cur.fetchone()
        return {"per_version": per, "stored_texts": total, "embedded_texts": embedded}
