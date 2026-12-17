"""Per-learner memory in Neon: calls, analysed turns and mistakes for the last 30 days.

Writes happen during a call (one card at a time) and at its end (the summary). Reads build two views:
  - learner_history(): what the tutor is told at call start ("since vs for: 9 times in 4 calls, 1 in
    the last 7 days"), so it can answer progress questions and steer practice;
  - progress(): the same plus per-call trends, for the /progress page.
The grouping and trend logic lives in pure functions (summarise_mistakes, call_trends), unit-tested
without a database.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import cache, db
from .patterns import IMPACT_ORDER, group_patterns
from .scorecard import score_call

RETENTION_DAYS = 30
RECENT_DAYS = 7          # "this week" vs the rest of the 30 days, for improving / not improving
RECENT_CALLS = 10        # calls listed (with scores) on the hub and /progress
MAX_CALL_SECS = 2 * 3600  # a call row without an end time never counts as longer than this
LEVELS = ("beginner", "intermediate", "advanced")
DEFAULT_PROFILE = {"topics": [], "level": "intermediate", "daily_goal_mins": 10, "onboarded_at": None}

# Read caches (backend/app/cache.py). Every write below drops what it changes, so a learner sees new data at once;
# the TTLs only bound how stale another path could make them.
PROFILE_TTL = 600
PROGRESS_TTL = 60
HISTORY_TTL = 60
REPORT_TTL = 600


def _changed(user_id: str | None = None, call_id: str | None = None) -> None:
    """Forget cached reads after a write: the learner's progress and history, and/or one call's report."""
    if user_id:
        cache.delete_prefix(f"progress:{user_id}:")
        cache.delete(f"history:{user_id}")
    if call_id:
        cache.delete(f"report:{call_id}")


# ---------------------------------------------------------------- writes
def purge_old(user_id: str) -> None:
    """Keep only the last 30 days (turns and mistakes go with their call)."""
    with db.connect() as conn:
        conn.execute("delete from calls where user_id = %s and started_at < now() - %s * interval '1 day'",
                     (user_id, RETENTION_DAYS))
    _changed(user_id)


def create_call(user_id: str, scenario: str, level: str, mode: str = "free", topic: str | None = None) -> str:
    with db.connect() as conn:
        row = conn.execute("insert into calls (user_id, scenario, level, mode, topic) values (%s, %s, %s, %s, %s) "
                           "returning id", (user_id, scenario, level, mode, topic)).fetchone()
    _changed(user_id)
    return str(row["id"])


def save_replies(call_id: str, replies: dict[int, str]) -> None:
    """The tutor's reply per learner turn, for turns saved before their reply was known."""
    with db.connect() as conn:
        for turn_no, text in replies.items():
            conn.execute("update turns set tutor_reply = %s where call_id = %s and turn_no = %s "
                         "and tutor_reply is null", (text, call_id, turn_no))
    _changed(call_id=call_id)


# ---------------------------------------------------------------- profile (onboarding)
def clean_profile(body: dict) -> dict:
    """Validate onboarding input: 3-5 distinct topics (1-40 characters each), a known level, a goal of
    5-60 minutes. Raises ValueError with a message fit for the learner."""
    raw = body.get("topics")
    if not isinstance(raw, list):
        raise ValueError("Pick 3 to 5 topics.")
    topics: list[str] = []
    for t in raw:
        if not isinstance(t, str):
            continue
        t = " ".join(t.split())[:40].strip()
        if t and t.lower() not in {x.lower() for x in topics}:
            topics.append(t)
    if not 3 <= len(topics) <= 5:
        raise ValueError("Pick 3 to 5 topics.")
    level = body.get("level", "intermediate")
    if level not in LEVELS:
        raise ValueError("Level must be beginner, intermediate or advanced.")
    goal = body.get("daily_goal_mins", 10)
    if isinstance(goal, bool) or not isinstance(goal, int) or not 5 <= goal <= 60:
        raise ValueError("Daily goal must be 5 to 60 minutes.")
    return {"topics": topics, "level": level, "daily_goal_mins": goal}


def _profile_out(row: dict | None) -> dict:
    if not row:
        return dict(DEFAULT_PROFILE)
    return {"topics": row["topics"] or [], "level": row["level"], "daily_goal_mins": row["daily_goal_mins"],
            "onboarded_at": row["onboarded_at"].isoformat() if row["onboarded_at"] else None}


def get_profile(user_id: str) -> dict:
    def load() -> dict:
        with db.connect() as conn:
            row = conn.execute("select topics, level, daily_goal_mins, onboarded_at from user_profiles "
                               "where user_id = %s", (user_id,)).fetchone()
        return _profile_out(row)
    return dict(cache.cached(f"profile:{user_id}", PROFILE_TTL, load))


def save_profile(user_id: str, profile: dict) -> dict:
    """Upsert the onboarding choices; the first save marks the learner as onboarded."""
    with db.connect() as conn:
        row = conn.execute(
            "insert into user_profiles (user_id, topics, level, daily_goal_mins, onboarded_at) "
            "values (%s, %s, %s, %s, now()) on conflict (user_id) do update set topics = excluded.topics, "
            "level = excluded.level, daily_goal_mins = excluded.daily_goal_mins, "
            "onboarded_at = coalesce(user_profiles.onboarded_at, excluded.onboarded_at), updated_at = now() "
            "returning topics, level, daily_goal_mins, onboarded_at",
            (user_id, json.dumps(profile["topics"]), profile["level"], profile["daily_goal_mins"])).fetchone()
    saved = _profile_out(row)
    cache.set(f"profile:{user_id}", saved, PROFILE_TTL)
    return dict(saved)


def save_card(call_id: str, user_id: str, card: dict) -> None:
    """Store one feedback card: the turn and each of its mistakes."""
    with db.connect() as conn:
        conn.execute(
            "insert into turns (call_id, user_id, turn_no, transcript, verbatim, corrected, natural_version, fluency, "
            "tutor_reply) values (%s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (call_id, turn_no) do nothing",
            (call_id, user_id, card["turn"], card.get("transcript", ""), card.get("verbatim") or None,
             card.get("corrected_sentence"), card.get("natural_version"),
             json.dumps(card["fluency"]) if card.get("fluency") else None, card.get("tutor_reply") or None))
        for m in card.get("mistakes", []):
            conn.execute(
                "insert into mistakes (call_id, user_id, turn_no, original, corrected, type, rule, impact, "
                "explanation) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (call_id, user_id, card["turn"], m["original"], m["corrected"], m.get("type", "other"),
                 m.get("rule", ""), m.get("impact", "medium"), m.get("explanation_hinglish", "")))
        conn.execute("update calls set turns = turns + 1 where id = %s", (call_id,))
    _changed(user_id, call_id)


def finish_call(call_id: str, summary: dict | None, latency: dict | None = None) -> None:
    with db.connect() as conn:
        row = conn.execute("update calls set ended_at = coalesce(ended_at, now()), summary = coalesce(%s, summary), "
                           "latency = coalesce(%s, latency) where id = %s returning user_id",
                           (json.dumps(summary) if summary else None, json.dumps(latency) if latency else None,
                            call_id)).fetchone()
    _changed(row["user_id"] if row else None, call_id)


# ---------------------------------------------------------------- pure summaries
def summarise_mistakes(rows: list[dict], now: datetime, recent_days: int = RECENT_DAYS) -> list[dict]:
    """Group mistake rows (newest first) into recurring patterns with counts and a trend.

    rows: {original, corrected, type, rule, impact, explanation, call_id, created_at}
    Each pattern: example (the most recent wording), count, calls, recent (last `recent_days`),
    earlier (rest of the window), last_seen, trend ∈ improving | still_frequent | new | steady.
    """
    cutoff = now - timedelta(days=recent_days)
    patterns = []
    for _, members in group_patterns(rows):
        latest = members[0]                                 # rows arrive newest first
        recent = sum(1 for m in members if m["created_at"] >= cutoff)
        earlier = len(members) - recent
        if earlier == 0:
            trend = "new"
        elif recent == 0:
            trend = "improving"
        elif recent >= earlier:
            trend = "still_frequent"
        else:
            trend = "steady"
        worst = min(members, key=lambda m: IMPACT_ORDER.get(m.get("impact"), 1))
        patterns.append({
            "original": latest["original"], "corrected": latest["corrected"], "type": latest["type"],
            "rule": latest.get("rule", ""), "explanation": latest.get("explanation", ""),
            "impact": worst.get("impact", "medium"), "count": len(members),
            "calls": len({m["call_id"] for m in members}), "recent": recent, "earlier": earlier,
            "last_seen": latest["created_at"].isoformat(), "trend": trend,
        })
    patterns.sort(key=lambda p: (-p["count"], IMPACT_ORDER.get(p["impact"], 1)))
    return patterns


def call_trends(calls: list[dict], turns: list[dict]) -> list[dict]:
    """Per call (oldest first): date, scenario, sentences, mistakes, avg words/min, fillers per sentence."""
    by_call: dict[str, list[dict]] = {}
    for t in turns:
        by_call.setdefault(str(t["call_id"]), []).append(t)
    out = []
    for c in sorted(calls, key=lambda c: c["started_at"]):
        ts = by_call.get(str(c["id"]), [])
        fl = [t["fluency"] for t in ts if t.get("fluency")]
        out.append({
            "call_id": str(c["id"]), "started_at": c["started_at"].isoformat(), "scenario": c["scenario"],
            "level": c["level"], "sentences": len(ts), "mistakes": int(c.get("mistakes") or 0),
            "avg_wpm": round(sum(f.get("words_per_minute", 0) for f in fl) / len(fl)) if fl else None,
            "fillers_per_sentence": round(sum(f.get("fillers", 0) for f in fl) / len(fl), 2) if fl else None,
        })
    return out


def zone(tz: str | None) -> ZoneInfo:
    """The learner's time zone (IANA name from the browser); UTC when missing or unknown."""
    try:
        return ZoneInfo(tz) if tz else ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def call_seconds(call: dict) -> int:
    """How long a call lasted: until it ended, else until its last analysed turn; capped at 2 hours."""
    end = call.get("ended_at") or call.get("last_turn_at") or call["started_at"]
    return int(max(0.0, min(MAX_CALL_SECS, (end - call["started_at"]).total_seconds())))


def streak_days(practice_days: set[date], today: date) -> int:
    """Consecutive days with practice, ending today, or yesterday if today has none yet (the streak is
    still alive until the day is over)."""
    day = today if today in practice_days else today - timedelta(days=1)
    n = 0
    while day in practice_days:
        n += 1
        day -= timedelta(days=1)
    return n


def day_stats(calls: list[dict], tz: ZoneInfo, now: datetime) -> dict:
    """streak_days, today_minutes and active_days_7d (the last seven days, oldest first, true = practised).
    A practice day = a call with at least one analysed sentence."""
    today = now.astimezone(tz).date()
    practice_days = {c["started_at"].astimezone(tz).date() for c in calls if (c.get("turns") or 0) > 0}
    today_secs = sum(call_seconds(c) for c in calls if c["started_at"].astimezone(tz).date() == today)
    return {"streak_days": streak_days(practice_days, today), "today_minutes": round(today_secs / 60, 1),
            "active_days_7d": [today - timedelta(days=i) in practice_days for i in range(6, -1, -1)]}


def recent_calls(calls: list[dict], turns: list[dict], mistakes: list[dict], limit: int = RECENT_CALLS) -> list[dict]:
    """Newest first: id, time, duration, scenario, mode, topic, level and the scorecard's overall score."""
    by_call_turns: dict[str, list[dict]] = {}
    by_call_mistakes: dict[str, list[dict]] = {}
    for t in turns:
        by_call_turns.setdefault(str(t["call_id"]), []).append(t)
    for m in mistakes:
        by_call_mistakes.setdefault(str(m["call_id"]), []).append(m)
    out = []
    for c in sorted(calls, key=lambda c: c["started_at"], reverse=True)[:limit]:
        cid = str(c["id"])
        score = score_call(by_call_turns.get(cid, []), by_call_mistakes.get(cid, []))
        out.append({"id": cid, "started_at": c["started_at"].isoformat(), "duration_s": call_seconds(c),
                    "scenario": c["scenario"], "mode": c.get("mode") or "free", "topic": c.get("topic"),
                    "level": c["level"], "sentences": score["sentences"], "overall_score": score["overall"]})
    return out


# ---------------------------------------------------------------- reads
def _load(user_id: str, days: int, conn=None) -> tuple[list[dict], list[dict], list[dict]]:
    if conn is None:
        with db.connect() as own:
            return _load(user_id, days, own)
    calls = conn.execute(
        "select c.id, c.scenario, c.level, c.mode, c.topic, c.started_at, c.ended_at, c.turns, "
        "(select count(*) from mistakes m where m.call_id = c.id) as mistakes, "
        "(select max(t.created_at) from turns t where t.call_id = c.id) as last_turn_at "
        "from calls c where c.user_id = %s and c.started_at >= now() - %s * interval '1 day' "
        "order by c.started_at desc", (user_id, days)).fetchall()
    turns = conn.execute(
        "select call_id, fluency, created_at from turns where user_id = %s "
        "and created_at >= now() - %s * interval '1 day'", (user_id, days)).fetchall()
    mistakes = conn.execute(
        "select call_id, original, corrected, type, rule, impact, explanation, created_at from mistakes "
        "where user_id = %s and created_at >= now() - %s * interval '1 day' and type <> 'hindi_word' "
        "order by created_at desc limit 2000", (user_id, days)).fetchall()
    return calls, turns, mistakes


def learner_history(user_id: str, days: int = RETENTION_DAYS, now: datetime | None = None) -> dict:
    """What the tutor needs at call start: totals, recurring mistakes with trends, speaking speed (cached briefly)."""
    if now is None and days == RETENTION_DAYS:
        return cache.cached(f"history:{user_id}", HISTORY_TTL,
                            lambda: learner_history(user_id, days, datetime.now(UTC)))
    now = now or datetime.now(UTC)
    calls, turns, mistakes = _load(user_id, days)
    trends = call_trends(calls, turns)
    speeds = [c["avg_wpm"] for c in trends if c["avg_wpm"]]
    return {
        "days": days,
        "calls": len(calls),
        "sentences": len(turns),
        "mistakes_total": len(mistakes),
        "patterns": summarise_mistakes(mistakes, now),
        "wpm_first": speeds[0] if speeds else None,
        "wpm_last": speeds[-1] if speeds else None,
        "last_call_at": calls[0]["started_at"].isoformat() if calls else None,
    }


def _load_scoring(call_ids: list[str], conn) -> list[dict]:
    """Every mistake of these calls, Hindi words included (they count towards vocabulary)."""
    if not call_ids:
        return []
    return conn.execute("select call_id, type, impact from mistakes where call_id = any(%s::uuid[])",
                        (call_ids,)).fetchall()


def progress(user_id: str, days: int = RETENTION_DAYS, tz: str | None = None) -> dict:
    """Everything the hub and the /progress page show (cached briefly; any write for this learner drops it)."""
    return cache.cached(f"progress:{user_id}:{zone(tz).key}:{days}", PROGRESS_TTL,
                        lambda: _progress(user_id, days, tz))


def _progress(user_id: str, days: int, tz: str | None) -> dict:
    now = datetime.now(UTC)
    with db.connect() as conn:                       # one connection for every query of the page
        calls, turns, mistakes = _load(user_id, days, conn)
        recent_ids = [str(c["id"]) for c in sorted(calls, key=lambda c: c["started_at"], reverse=True)[:RECENT_CALLS]]
        scoring = _load_scoring(recent_ids, conn)
    return {
        "days": days,
        "calls": len(calls),
        "sentences": len(turns),
        "mistakes_total": len(mistakes),
        "patterns": summarise_mistakes(mistakes, now),
        "per_call": call_trends(calls, turns),
        **day_stats(calls, zone(tz), now),
        "recent_calls": recent_calls(calls, turns, scoring),
    }


def build_report(call: dict, turns: list[dict], mistakes: list[dict]) -> dict:
    """The post-call scorecard: call facts, ordered turns with their mistakes, pillar scores and totals."""
    by_turn: dict[int, list[dict]] = {}
    for m in mistakes:
        by_turn.setdefault(m["turn_no"], []).append({
            "original": m["original"], "corrected": m["corrected"], "type": m["type"], "rule": m.get("rule", ""),
            "impact": m.get("impact", "medium"), "explanation_hinglish": m.get("explanation", "")})
    out_turns = []
    for t in sorted(turns, key=lambda t: t["turn_no"]):
        out_turns.append({
            "turn_no": t["turn_no"], "said": t.get("verbatim") or t["transcript"], "transcript": t["transcript"],
            "corrected": t.get("corrected") or "", "natural_version": t.get("natural_version") or "",
            "tutor_reply": t.get("tutor_reply") or "", "fluency": t.get("fluency"),
            "mistakes": sorted(by_turn.get(t["turn_no"], []), key=lambda m: IMPACT_ORDER.get(m["impact"], 1)),
        })
    fl = [t["fluency"] for t in turns if t.get("fluency")]
    wpm = [f.get("words_per_minute", 0) for f in fl if f.get("words_per_minute")]
    return {
        "call": {"id": str(call["id"]), "started_at": call["started_at"].isoformat(),
                 "ended_at": call["ended_at"].isoformat() if call.get("ended_at") else None,
                 "duration_s": call_seconds(call), "scenario": call["scenario"], "level": call["level"],
                 "mode": call.get("mode") or "free", "topic": call.get("topic")},
        "turns": out_turns,
        "scores": score_call(turns, mistakes),
        "stats": {"avg_wpm": round(sum(wpm) / len(wpm)) if wpm else None,
                  "fillers": sum(f.get("fillers", 0) for f in fl), "words": sum(f.get("words", 0) for f in fl),
                  "mistakes": len(mistakes)},
        "repeated": ((call.get("summary") or {}).get("repeated")) or [],
    }


def call_report(user_id: str, call_id: str) -> dict | None:
    """The scorecard for one of this learner's calls, or None (unknown id, or someone else's call). A finished
    call's report is cached (with its owner, so it is only ever served to them) until something changes it."""
    try:
        uuid.UUID(call_id)
    except ValueError:
        return None
    hit = cache.get(f"report:{call_id}")
    if hit is not None:
        owner, report = hit
        return report if owner == user_id else None
    report = _call_report(user_id, call_id)
    if report and report["call"]["ended_at"]:
        cache.set(f"report:{call_id}", (user_id, report), REPORT_TTL)
    return report


def _call_report(user_id: str, call_id: str) -> dict | None:
    with db.connect() as conn:
        call = conn.execute(
            "select c.id, c.scenario, c.level, c.mode, c.topic, c.started_at, c.ended_at, c.summary, "
            "(select max(t.created_at) from turns t where t.call_id = c.id) as last_turn_at "
            "from calls c where c.id = %s and c.user_id = %s", (call_id, user_id)).fetchone()
        if not call:
            return None
        turns = conn.execute(
            "select turn_no, transcript, verbatim, corrected, natural_version, fluency, tutor_reply from turns "
            "where call_id = %s order by turn_no", (call_id,)).fetchall()
        mistakes = conn.execute(
            "select turn_no, original, corrected, type, rule, impact, explanation from mistakes "
            "where call_id = %s order by turn_no, id", (call_id,)).fetchall()
    return build_report(call, turns, mistakes)
