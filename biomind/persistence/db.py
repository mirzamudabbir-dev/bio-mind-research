"""Thread-safe, auto-reconnecting PostgreSQL connection proxy (stdlib only).

Prevents the classic single-shared-psycopg-connection failure mode in FastAPI
and long-running workers:
- One independent connection per thread (no cross-thread cursor collisions).
- Automatically checks connection health (`closed` / `broken`) and reconnects.
- Automatically rolls back aborted transactions (`INERROR`) before returning a
  connection or after a raised exception.
- Zero extra dependencies beyond `psycopg`.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Iterator


class ThreadLocalConnection:
    """Drop-in psycopg connection proxy backed by one reconnecting connection per thread."""

    def __init__(
        self,
        database_url: str,
        *,
        connect_timeout: int = 20,
        autocommit: bool = False,
    ) -> None:
        cleaned = database_url.strip()
        if not cleaned:
            raise ValueError("database_url cannot be empty.")
        self._database_url = cleaned
        self._connect_timeout = connect_timeout
        self._autocommit = autocommit
        self._local = threading.local()

    def _get_conn(self) -> Any:
        import psycopg

        conn = getattr(self._local, "conn", None)
        if conn is not None and (getattr(conn, "closed", False) or getattr(conn, "broken", False)):
            try:
                conn.close()
            except Exception:
                pass
            conn = None

        if conn is None:
            conn = psycopg.connect(
                self._database_url,
                connect_timeout=self._connect_timeout,
                autocommit=self._autocommit,
            )
            self._local.conn = conn
        else:
            # Clear any aborted transaction left by an earlier failed statement.
            try:
                tx_status = getattr(getattr(conn, "info", None), "transaction_status", None)
                if tx_status is not None and int(tx_status) == 3:  # pq.TransactionStatus.INERROR
                    conn.rollback()
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
                conn = psycopg.connect(
                    self._database_url,
                    connect_timeout=self._connect_timeout,
                    autocommit=self._autocommit,
                )
                self._local.conn = conn
        return conn

    @contextmanager
    def cursor(self, *args: Any, **kwargs: Any) -> Iterator[Any]:
        conn = self._get_conn()
        cur = conn.cursor(*args, **kwargs)
        try:
            yield cur
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                cur.close()
            except Exception:
                pass

    def commit(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None and not getattr(conn, "closed", False):
            conn.commit()

    def rollback(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None and not getattr(conn, "closed", False):
            conn.rollback()

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            finally:
                self._local.conn = None
