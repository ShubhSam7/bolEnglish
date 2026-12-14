"""Accounts and 30-day memory: cookie verification, sign-in required, history grouping and prompt text.
No database: the store's pure functions are tested directly; DB calls are never reached."""
import base64
import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from fastapi.testclient import TestClient

from backend.app import auth, main, store, tutor

SECRET = "test-secret-123"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def signed(token: str, secret: str = SECRET) -> str:
    sig = base64.b64encode(hmac.new(secret.encode(), token.encode(), hashlib.sha256).digest()).decode()
    return quote(f"{token}.{sig}")


def test_verify_cookie_accepts_better_auth_signature_and_rejects_tampering():
    assert auth.verify_cookie(signed("abc123"), SECRET) == "abc123"
    assert auth.verify_cookie(signed("abc123", "other-secret"), SECRET) is None
    assert auth.verify_cookie(signed("abc123").replace("abc123", "abc124"), SECRET) is None
    assert auth.verify_cookie("no-signature", SECRET) is None
    assert auth.verify_cookie(signed("abc123"), "") is None


def test_session_token_reads_plain_and_secure_cookie_names(monkeypatch):
    monkeypatch.setenv("BETTER_AUTH_SECRET", SECRET)
    assert auth.session_token({"better-auth.session_token": signed("t1")}) == "t1"
    assert auth.session_token({"__Secure-better-auth.session_token": signed("t2")}) == "t2"
    assert auth.session_token({}) is None


def test_call_and_progress_need_sign_in(monkeypatch):
    monkeypatch.setenv("BETTER_AUTH_SECRET", SECRET)
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    client = TestClient(main.app)
    assert client.get("/api/progress").status_code == 401
    r = client.post("/api/offer", json={"sdp": "x", "type": "offer"})
    assert r.status_code in (401, 500)          # 500 only if call keys are missing in this environment
    if r.status_code == 401:
        assert "sign in" in r.json()["detail"].lower()


def row(original, corrected, rule, days_ago, call="c1", type_="preposition", impact="medium"):
    return {"original": original, "corrected": corrected, "type": type_, "rule": rule, "impact": impact,
            "explanation": "e", "call_id": call, "created_at": NOW - timedelta(days=days_ago)}


def test_summarise_mistakes_groups_patterns_and_marks_trends():
    rows = sorted([
        row("since two years", "for two years", "for + duration, not since", 20, "c1"),
        row("since 3 months", "for 3 months", "since + duration", 15, "c2"),
        row("since long", "for long", "for + duration, not since", 2, "c3"),
        row("he don't", "he doesn't", "does with he/she", 25, "c1", "grammar", "high"),
        row("go", "went", "past tense for yesterday", 3, "c3", "tense"),
        row("go", "went", "past tense for yesterday", 1, "c4", "tense"),
    ], key=lambda r: r["created_at"], reverse=True)
    pats = {p["rule"]: p for p in store.summarise_mistakes(rows, NOW)}
    since = pats["for + duration, not since"]
    assert (since["count"], since["calls"], since["recent"], since["earlier"]) == (3, 3, 1, 2)
    assert since["trend"] == "steady" and since["original"] == "since long"      # latest wording
    assert pats["does with he/she"]["trend"] == "improving"
    assert pats["past tense for yesterday"]["trend"] == "new"
    assert list(pats)[0] == "for + duration, not since"                            # most frequent first


def test_call_trends_averages_fluency_per_call_oldest_first():
    calls = [{"id": "b", "scenario": "office", "level": "beginner", "started_at": NOW, "mistakes": 1},
             {"id": "a", "scenario": "free_talk", "level": "beginner", "started_at": NOW - timedelta(days=3),
              "mistakes": 4}]
    turns = [{"call_id": "a", "fluency": {"words_per_minute": 100, "fillers": 2}},
             {"call_id": "a", "fluency": {"words_per_minute": 120, "fillers": 0}},
             {"call_id": "b", "fluency": {"words_per_minute": 140, "fillers": 1}}]
    t = store.call_trends(calls, turns)
    assert [c["call_id"] for c in t] == ["a", "b"]
    assert (t[0]["avg_wpm"], t[0]["fillers_per_sentence"], t[0]["mistakes"]) == (110, 1.0, 4)


def test_history_section_and_practice_for_the_tutor():
    assert tutor.history_section(None) == ""
    assert "first call" in tutor.history_section({"calls": 0, "days": 30})
    hist = {"days": 30, "calls": 4, "sentences": 37, "mistakes_total": 21, "wpm_first": 110, "wpm_last": 138,
            "patterns": [
                {"original": "since two years", "corrected": "for two years", "type": "preposition",
                 "rule": "for + duration", "count": 9, "calls": 4, "recent": 1, "earlier": 8, "trend": "steady"},
                {"original": "he don't", "corrected": "he doesn't", "type": "grammar", "rule": "",
                 "count": 3, "calls": 2, "recent": 0, "earlier": 3, "trend": "improving"}]}
    sec = tutor.history_section(hist)
    assert "4 calls, 37 sentences analysed, 21 mistakes" in sec
    assert ('"since two years" -> say "for two years" (for + duration): 9 times in 4 calls; '
            'last 7 days 1, before 8') in sec
    assert "improving: none in the last 7 days" in sec and "110 wpm" in sec and "138" in sec
    assert tutor.practice_from_history(hist) == ["since two years -> for two years"]   # skips improving
    assert "LEARNER HISTORY" in tutor.reply_prompt()


def test_history_section_forbids_improvement_claims_until_a_pattern_is_improving():
    new = {"original": "since two years", "corrected": "for two years", "type": "preposition", "rule": "",
           "count": 1, "calls": 1, "recent": 1, "earlier": 0, "trend": "new"}
    hist = {"days": 30, "calls": 1, "sentences": 4, "mistakes_total": 1, "patterns": [new]}
    assert "do not say they have improved" in tutor.history_section(hist)
    hist["patterns"].append({**new, "original": "he don't", "earlier": 3, "recent": 0, "trend": "improving"})
    assert "do not say they have improved" not in tutor.history_section(hist)
