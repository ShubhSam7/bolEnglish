"""Neon Postgres access (DATABASE_URL). Small, synchronous helpers; async callers use asyncio.to_thread.

    python -m backend.app.db migrate     # create / update the app tables (backend/db/schema.sql)

Connections come from one process-wide pool, so a request reuses an open TLS connection instead of paying a new
handshake (seconds when the server and the database are far apart, research log R14/R16). DATABASE_URL points at
Neon's PgBouncer pooler, which doesn't support prepared statements in transaction mode, so they are switched off.
"""
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

from . import config  # noqa: F401  (loads .env)

SCHEMA = Path(__file__).resolve().parents[1] / "db" / "schema.sql"
POOL_MIN, POOL_MAX = 1, 10
POOL_MAX_IDLE_SECS = 300     # close connections idle this long (Neon's pooler drops idle ones anyway)


class DBNotConfigured(RuntimeError):
    pass


def url() -> str:
    u = os.getenv("DATABASE_URL", "")
    if not u:
        raise DBNotConfigured("DATABASE_URL is not set in .env (Neon connection string)")
    return u


def _conn_kwargs() -> dict:
    from psycopg.rows import dict_row
    return {"row_factory": dict_row, "prepare_threshold": None, "connect_timeout": 15}


_pool = None
_pool_lock = threading.Lock()


def pool():
    """The shared connection pool, created on first use (tests and the text page never open it)."""
    global _pool
    with _pool_lock:
        if _pool is None:
            from psycopg_pool import ConnectionPool
            _pool = ConnectionPool(url(), min_size=POOL_MIN, max_size=POOL_MAX, max_idle=POOL_MAX_IDLE_SECS,
                                   kwargs=_conn_kwargs(), check=ConnectionPool.check_connection,
                                   name="bolenglish", open=True)
        return _pool


def close_pool() -> None:
    """Close the pool on shutdown (main.lifespan)."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


@contextmanager
def connect():
    """A pooled connection; commits on success, rolls back on an exception, then goes back to the pool."""
    with pool().connection() as conn:
        yield conn


def migrate() -> None:
    import psycopg

    with psycopg.connect(url(), **_conn_kwargs()) as conn:   # one-off: no pool needed
        conn.execute(SCHEMA.read_text())


if __name__ == "__main__":
    if sys.argv[1:] == ["migrate"]:
        migrate()
        print("schema applied")
    else:
        sys.exit("usage: python -m backend.app.db migrate")
