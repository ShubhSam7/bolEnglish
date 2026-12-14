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
from datetime import UTC, datetime, timedelta

from . import db
from .patterns import IMPACT_ORDER, group_patterns

RETENTION_DAYS = 30
RECENT_DAYS = 7          # "this week" vs the rest of the 30 days, for improving / not improving


# ---------------------------------------------------------------- writes
def purge_old(user_id: str) -> None:
    """Keep only the last 30 days (turns and mistakes go with their call)."""
    with db.connect() as conn:
        conn.execute("delete from calls where user_id = %s and started_at < now() - %s * interval '1 day'",
                     (user_id, RETENTION_DAYS))


def create_call(user_id: str, scenario: str, level: str) -> str:
    with db.connect() as conn:
        row = conn.execute("insert into calls (user_id, scenario, level) values (%s, %s, %s) returning id",
                           (user_id, scenario, level)).fetchone()
    return str(row["id"])


def save_card(call_id: str, user_id: str, card: dict) -> None:
    """Store one feedback card: the turn and each of its mistakes."""
    with db.connect() as conn:
        conn.execute(
            "insert into turns (call_id, user_id, turn_no, transcript, verbatim, corrected, natural_version, fluency) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s) on conflict (call_id, turn_no) do nothing",
            (call_id, user_id, card["turn"], card.get("transcript", ""), card.get("verbatim") or None,
             card.get("corrected_sentence"), card.get("natural_version"),
             json.dumps(card["fluency"]) if card.get("fluency") else None))
        for m in card.get("mistakes", []):
            conn.execute(
                "insert into mistakes (call_id, user_id, turn_no, original, corrected, type, rule, impact, "
                "explanation) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (call_id, user_id, card["turn"], m["original"], m["corrected"], m.get("type", "other"),
                 m.get("rule", ""), m.get("impact", "medium"), m.get("explanation_hinglish", "")))
        conn.execute("update calls set turns = turns + 1 where id = %s", (call_id,))


def finish_call(call_id: str, summary: dict | None, latency: dict | None = None) -> None:
    with db.connect() as conn:
        conn.execute("update calls set ended_at = coalesce(ended_at, now()), summary = coalesce(%s, summary), "
                     "latency = coalesce(%s, latency) where id = %s",
                     (json.dumps(summary) if summary else None, json.dumps(latency) if latency else None, call_id))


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


# ---------------------------------------------------------------- reads
def _load(user_id: str, days: int) -> tuple[list[dict], list[dict], list[dict]]:
    with db.connect() as conn:
        calls = conn.execute(
            "select c.id, c.scenario, c.level, c.started_at, c.turns, "
            "(select count(*) from mistakes m where m.call_id = c.id) as mistakes "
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
    """What the tutor needs at call start: totals, recurring mistakes with trends, speaking speed."""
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


def progress(user_id: str, days: int = RETENTION_DAYS) -> dict:
    """Everything the /progress page shows."""
    now = datetime.now(UTC)
    calls, turns, mistakes = _load(user_id, days)
    return {
        "days": days,
        "calls": len(calls),
        "sentences": len(turns),
        "mistakes_total": len(mistakes),
        "patterns": summarise_mistakes(mistakes, now),
        "per_call": call_trends(calls, turns),
    }
