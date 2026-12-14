"""Who is calling? Verifies the Better Auth session cookie set by the Next.js app.

Better Auth signs the cookie as  urlencode(token + "." + base64(HMAC-SHA256(BETTER_AUTH_SECRET, token))).
We check that signature first (a forged or tampered cookie never reaches the database), then look the
token up in Better Auth's "session" table in the same Neon database.
"""
import base64
import hashlib
import hmac
import os
from urllib.parse import unquote

from . import db  # db imports config, which loads .env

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
    """{"id", "name", "email"} for a live session, else None."""
    with db.connect() as conn:
        return conn.execute(
            'select u.id, u.name, u.email from "session" s join "user" u on u.id = s."userId" '
            'where s.token = %s and s."expiresAt" > now()', (token,)).fetchone()


def current_user(cookies: dict[str, str]) -> dict | None:
    token = session_token(cookies)
    return user_for_token(token) if token else None
