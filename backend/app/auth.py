"""Who is calling? Verifies the Better Auth session cookie set by the Next.js app.

Better Auth signs the cookie as  urlencode(token + "." + base64(HMAC-SHA256(BETTER_AUTH_SECRET, token))).
We check that signature first (a forged or tampered cookie never reaches the database), then look the
token up in Better Auth's "session" table in the same Neon database.

The lookup is cached per token for SESSION_CACHE_SECS (and never past the session's own expiry), so a page that
makes several API calls pays for one database trip. Signing out therefore takes up to that long to reach the API.
"""
import base64
import hashlib
import hmac
import os
from datetime import UTC, datetime
from urllib.parse import unquote

from . import cache, db  # db imports config, which loads .env

SESSION_CACHE_SECS = 60

COOKIE_NAMES = ("__Secure-better-auth.session_token", "better-auth.session_token")


def verify_cookie(raw: str, secret: str) -> str | None:
    """The session token if the cookie's signature is valid, else None."""
    if not raw or not secret:
        return None
    token, _, signature = unquote(raw).rpartition(".")
    if not token or not signature:
        return None
    expected = base64.b64encode(hmac.new(secret.encode(), token.encode(), hashlib.sha256).digest()).decode()
    return token if hmac.compare_digest(expected, signature) else None


def session_token(cookies: dict[str, str]) -> str | None:
    secret = os.getenv("BETTER_AUTH_SECRET", "")
    for name in COOKIE_NAMES:
        if name in cookies:
            return verify_cookie(cookies[name], secret)
    return None


def user_for_token(token: str) -> dict | None:
    """{"id", "name", "email", "expires_at"} for a live session, else None."""
    with db.connect() as conn:
        return conn.execute(
            'select u.id, u.name, u.email, s."expiresAt" as expires_at from "session" s '
            'join "user" u on u.id = s."userId" where s.token = %s and s."expiresAt" > now()', (token,)).fetchone()


def _cached_user(token: str) -> dict | None:
    key = f"session:{token}"
    hit = cache.get(key)
    if hit is not None:
        expires = hit.get("expires_at")
        if expires is None or expires > datetime.now(UTC):
            return {k: v for k, v in hit.items() if k != "expires_at"}
        cache.delete(key)
    row = user_for_token(token)
    if row:
        expires = row.get("expires_at")
        ttl = SESSION_CACHE_SECS
        if expires is not None:
            ttl = min(ttl, max(0.0, (expires - datetime.now(UTC)).total_seconds()))
        if ttl > 0:
            cache.set(key, dict(row), ttl)
        return {k: v for k, v in row.items() if k != "expires_at"}
    return None


def current_user(cookies: dict[str, str]) -> dict | None:
    token = session_token(cookies)
    return _cached_user(token) if token else None
