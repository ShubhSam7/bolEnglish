"""Backend speed (R16): connection pool, sign-in cache, read caches and their invalidation. No database."""
import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest

from backend.app import auth, cache, db, store

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


# ---------------------------------------------------------------- cache module
def test_cache_expires_after_ttl(monkeypatch):
    clock = {"t": 100.0}
    monkeypatch.setattr(cache.time, "monotonic", lambda: clock["t"])
    cache.set("a", 1, ttl=10)
    assert cache.get("a") == 1
    clock["t"] = 111
    assert cache.get("a") is None


def test_cache_is_bounded_and_prefix_delete(monkeypatch):
    monkeypatch.setattr(cache, "MAX_ENTRIES", 3)
    for k in ("p:1", "p:2", "q:1", "q:2"):
        cache.set(k, k, ttl=60)
    assert cache.get("p:1") is None                       # oldest evicted
    cache.delete_prefix("q:")
    assert cache.get("q:1") is None and cache.get("p:2") == "p:2"


def test_cached_computes_once():
    calls = []
    assert cache.cached("k", 60, lambda: calls.append(1) or "v") == "v"
    assert cache.cached("k", 60, lambda: calls.append(1) or "v") == "v"
    assert calls == [1]


# ---------------------------------------------------------------- sign-in cache
def test_session_lookup_is_cached_until_ttl_or_expiry(monkeypatch):
    monkeypatch.setattr(auth, "session_token", lambda cookies: "tok")
    hits = []
    expires = datetime.now(UTC) + timedelta(days=5)
    monkeypatch.setattr(auth, "user_for_token", lambda t: hits.append(t) or
                        {"id": "u1", "name": "A", "email": "a@x", "expires_at": expires})
    assert auth.current_user({}) == {"id": "u1", "name": "A", "email": "a@x"}
    assert auth.current_user({}) == {"id": "u1", "name": "A", "email": "a@x"}
    assert hits == ["tok"]                                 # second request: no database trip
    cache.delete("session:tok")
    auth.current_user({})
    assert hits == ["tok", "tok"]


def test_session_past_its_expiry_is_looked_up_again(monkeypatch):
    monkeypatch.setattr(auth, "session_token", lambda cookies: "tok")
    cache.set("session:tok", {"id": "u1", "name": "A", "email": "a", "expires_at": datetime.now(UTC) - timedelta(1)},
              ttl=60)
    monkeypatch.setattr(auth, "user_for_token", lambda t: None)   # the session is gone in the database
    assert auth.current_user({}) is None


def test_unknown_session_is_not_cached(monkeypatch):
    monkeypatch.setattr(auth, "session_token", lambda cookies: "bad")
    hits = []
    monkeypatch.setattr(auth, "user_for_token", lambda t: hits.append(t) or None)
    auth.current_user({})
    auth.current_user({})
    assert hits == ["bad", "bad"]


# ---------------------------------------------------------------- pool
def test_pool_is_created_once_and_reused(monkeypatch):
    import psycopg_pool

    made = []

    class FakePool:
        check_connection = staticmethod(lambda conn: None)

        def __init__(self, url, **kw):
            made.append(kw)

        @contextmanager
        def connection(self):
            yield "conn"

        def close(self):
            made.append("closed")

    monkeypatch.setattr(psycopg_pool, "ConnectionPool", FakePool)
    monkeypatch.setenv("DATABASE_URL", "postgres://x")
    monkeypatch.setattr(db, "_pool", None)
    with db.connect() as a, db.connect() as b:
        assert a == b == "conn"
    assert len(made) == 1
    assert made[0]["kwargs"]["prepare_threshold"] is None      # Neon's PgBouncer pooler: no prepared statements
    db.close_pool()
    assert made[-1] == "closed" and db._pool is None


# ---------------------------------------------------------------- read caches and invalidation
class FakeConn:
    def __init__(self, row=None):
        self.sql = []
        self.row = row

    def execute(self, sql, params=()):
        self.sql.append(sql)
        return self

    def fetchone(self):
        return self.row

    def fetchall(self):
        return []


def fake_connect(conn):
    @contextmanager
    def connect():
        yield conn
    return connect


def test_progress_is_cached_and_a_write_drops_it(monkeypatch):
    runs = []
    monkeypatch.setattr(store, "_progress", lambda uid, days, tz: runs.append(uid) or {"calls": len(runs)})
    assert store.progress("u1", tz="Asia/Kolkata") == {"calls": 1}
    assert store.progress("u1", tz="Asia/Kolkata") == {"calls": 1}       # cached
    monkeypatch.setattr(db, "connect", fake_connect(FakeConn()))
    store.save_card("c1", "u1", {"turn": 1, "mistakes": []})
    assert store.progress("u1", tz="Asia/Kolkata") == {"calls": 2}       # recomputed after the write


def test_finish_call_drops_its_learners_caches(monkeypatch):
    cache.set("progress:u1:UTC:30", {"x": 1}, 60)
    cache.set("history:u1", {"x": 1}, 60)
    cache.set("report:c1", ("u1", {"x": 1}), 60)
    monkeypatch.setattr(db, "connect", fake_connect(FakeConn(row={"user_id": "u1"})))
    store.finish_call("c1", None)
    assert cache.get("progress:u1:UTC:30") is None and cache.get("history:u1") is None
    assert cache.get("report:c1") is None


def test_profile_is_cached_and_save_updates_it(monkeypatch):
    loads = []
    conn = FakeConn(row={"topics": ["Food", "Cricket", "Tech"], "level": "advanced", "daily_goal_mins": 15,
                         "onboarded_at": NOW})
    monkeypatch.setattr(db, "connect", fake_connect(conn))
    real_execute = conn.execute
    conn.execute = lambda sql, params=(): loads.append(sql) or real_execute(sql, params)
    assert store.get_profile("u1")["level"] == "advanced"
    store.get_profile("u1")
    assert len(loads) == 1
    conn.row = {**conn.row, "level": "beginner"}
    store.save_profile("u1", {"topics": ["Food", "Cricket", "Tech"], "level": "beginner", "daily_goal_mins": 15})
    assert store.get_profile("u1")["level"] == "beginner" and len(loads) == 2   # no extra read after the save


def test_finished_reports_are_cached_for_their_owner_only(monkeypatch):
    built = []
    report = {"call": {"id": "c", "ended_at": NOW.isoformat()}}
    monkeypatch.setattr(store, "_call_report", lambda uid, cid: built.append(uid) or (report if uid == "u1" else None))
    cid = "11111111-1111-1111-1111-111111111111"
    assert store.call_report("u1", cid) == report
    assert store.call_report("u1", cid) == report and built == ["u1"]      # served from cache
    assert store.call_report("u2", cid) is None and built == ["u1"]       # never someone else's


def test_unfinished_reports_are_not_cached(monkeypatch):
    built = []
    monkeypatch.setattr(store, "_call_report", lambda uid, cid: built.append(uid) or {"call": {"ended_at": None}})
    cid = "11111111-1111-1111-1111-111111111111"
    store.call_report("u1", cid)
    store.call_report("u1", cid)
    assert built == ["u1", "u1"]


# ---------------------------------------------------------------- call start
def test_call_start_loads_memory_without_purging(monkeypatch):
    from backend.call import bot
    seen = []
    monkeypatch.setattr(store, "purge_old", lambda uid: pytest.fail("purge must not run at call start"))
    monkeypatch.setattr(store, "get_profile", lambda uid: seen.append("profile") or {"topics": [], "level": "beginner"})
    monkeypatch.setattr(store, "learner_history", lambda uid: seen.append("history") or {"calls": 0, "patterns": []})
    monkeypatch.setattr(store, "create_call", lambda *a: seen.append(("create",) + a) or "call-1")
    memory = asyncio.run(bot.load_memory({"id": "u1", "name": "A", "email": "a"}, {"mode": "free"}))
    assert memory.call_id == "call-1" and memory.profile["level"] == "beginner"
    assert seen[-1] == ("create", "u1", "free_talk", "beginner", "free", None)
