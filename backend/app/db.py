"""Neon Postgres access (DATABASE_URL). Small, synchronous helpers; async callers use asyncio.to_thread.

    python -m backend.app.db migrate     # create / update the app tables (backend/db/schema.sql)
"""
import os
import sys
from contextlib import contextmanager
from pathlib import Path

from . import config  # noqa: F401  (loads .env)

SCHEMA = Path(__file__).resolve().parents[1] / "db" / "schema.sql"


class DBNotConfigured(RuntimeError):
    pass


def url() -> str:
    u = os.getenv("DATABASE_URL", "")
    if not u:
        raise DBNotConfigured("DATABASE_URL is not set in .env (Neon connection string)")
    return u


@contextmanager
def connect():
    """A short-lived connection (Neon's pooler handles pooling); commits on success."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(url(), row_factory=dict_row, connect_timeout=15) as conn:
        yield conn


def migrate() -> None:
    with connect() as conn:
        conn.execute(SCHEMA.read_text())


if __name__ == "__main__":
    if sys.argv[1:] == ["migrate"]:
        migrate()
        print("schema applied")
    else:
        sys.exit("usage: python -m backend.app.db migrate")
