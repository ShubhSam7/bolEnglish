"""A tiny in-process TTL cache (thread-safe, bounded), so repeat reads skip the database.

One Railway replica serves every request, so a process-local cache is enough. If the API ever runs on several
replicas, put Redis (e.g. Upstash) behind these same functions, or the replicas will serve stale copies after a write
lands on another one.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any

MAX_ENTRIES = 2000

_data: OrderedDict[str, tuple[float, Any]] = OrderedDict()
_lock = threading.Lock()
_MISSING = object()


def get(key: str, default: Any = None) -> Any:
    with _lock:
        item = _data.get(key)
        if item is None:
            return default
        expires, value = item
        if expires <= time.monotonic():
            del _data[key]
            return default
        _data.move_to_end(key)
        return value


def set(key: str, value: Any, ttl: float) -> None:  # noqa: A001 - mirrors dict-like naming
    with _lock:
        _data[key] = (time.monotonic() + ttl, value)
        _data.move_to_end(key)
        while len(_data) > MAX_ENTRIES:
            _data.popitem(last=False)


def delete(key: str) -> None:
    with _lock:
        _data.pop(key, None)


def delete_prefix(prefix: str) -> None:
    with _lock:
        for key in [k for k in _data if k.startswith(prefix)]:
            del _data[key]


def clear() -> None:
    with _lock:
        _data.clear()


def cached(key: str, ttl: float, compute):
    """The cached value for `key`, or compute(), store and return it."""
    value = get(key, _MISSING)
    if value is _MISSING:
        value = compute()
        set(key, value, ttl)
    return value
