"""Practice studio backend: onboarding profile, streak and today's minutes, scorecard scores, the call report,
and the call options (topics, 60-second sprint, missions, Natural Flow). No database: store functions are
tested as pure functions, endpoints with the store patched."""
import asyncio
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.app import auth, main, scorecard, store, tutor
from backend.call import bot
from backend.call.session import CallSession

NOW = datetime(2026, 12, 17, 6, 30, tzinfo=UTC)          # 12:00 in Kolkata
IST = ZoneInfo("Asia/Kolkata")
USER = {"id": "u1", "name": "Asha Rao", "email": "a@x"}


def signed_in(monkeypatch, user=USER):
    monkeypatch.setattr(auth, "current_user", lambda cookies: user)


# ---------------------------------------------------------------- profile
def test_clean_profile_accepts_three_to_five_distinct_topics():
    p = store.clean_profile({"topics": [" Cricket ", "Food", "cricket", "Tech  &  Career"], "level": "advanced",
                             "daily_goal_mins": 15})
    assert p == {"topics": ["Cricket", "Food", "Tech & Career"], "level": "advanced", "daily_goal_mins": 15}


@pytest.mark.parametrize("body, message", [
    ({"topics": ["a", "b"]}, "3 to 5"),
    ({"topics": ["a", "b", "c", "d", "e", "f"]}, "3 to 5"),
    ({"topics": "abc"}, "3 to 5"),
    ({"topics": ["a", "b", "c"], "level": "expert"}, "Level"),
    ({"topics": ["a", "b", "c"], "daily_goal_mins": 2}, "5 to 60"),
    ({"topics": ["a", "b", "c"], "daily_goal_mins": True}, "5 to 60"),
])
def test_clean_profile_rejects_bad_input(body, message):
    with pytest.raises(ValueError, match=message):
        store.clean_profile(body)


def test_profile_endpoints_need_sign_in_and_validate(monkeypatch):
    client = TestClient(main.app)
    monkeypatch.setattr(auth, "current_user", lambda cookies: None)
    assert client.get("/api/profile").status_code == 401
    assert client.put("/api/profile", json={}).status_code == 401

    signed_in(monkeypatch)
    saved = {}
    monkeypatch.setattr(store, "get_profile", lambda uid: dict(store.DEFAULT_PROFILE))
    monkeypatch.setattr(store, "save_profile", lambda uid, p: saved.update(uid=uid, **p) or
                        {**p, "onboarded_at": "2026-12-17T06:30:00+00:00"})
    assert client.get("/api/profile").json()["onboarded_at"] is None
    assert client.put("/api/profile", json={"topics": ["Food"]}).status_code == 422
    r = client.put("/api/profile", json={"topics": ["Food", "Cricket", "Travel"], "level": "beginner"})
    assert r.status_code == 200 and r.json()["onboarded_at"]
    assert saved == {"uid": "u1", "topics": ["Food", "Cricket", "Travel"], "level": "beginner", "daily_goal_mins": 10}


# ---------------------------------------------------------------- streak and today
def test_streak_counts_back_from_today_or_yesterday():
    today = date(2026, 12, 17)
    days = {today - timedelta(days=d) for d in (0, 1, 2, 4)}
    assert store.streak_days(days, today) == 3
    assert store.streak_days(days - {today}, today) == 2          # nothing yet today: still alive
    assert store.streak_days({today - timedelta(days=2)}, today) == 0
    assert store.streak_days(set(), today) == 0


def call(started, minutes=None, turns=1, last_turn_min=None, **kw):
    return {"id": kw.get("id", "c"), "started_at": started, "turns": turns,
            "ended_at": started + timedelta(minutes=minutes) if minutes is not None else None,
            "last_turn_at": started + timedelta(minutes=last_turn_min) if last_turn_min is not None else None,
            "scenario": "free_talk", "level": "intermediate", "mode": kw.get("mode", "free"), "topic": None}


def test_day_stats_uses_the_learners_time_zone_and_skips_empty_calls():
    calls = [
        call(NOW - timedelta(hours=1), minutes=6),                       # today in IST
        call(NOW - timedelta(hours=2), minutes=None, last_turn_min=3),   # today, dropped: until last turn
        call(NOW - timedelta(days=1), minutes=5),                        # yesterday
        call(NOW - timedelta(days=2), minutes=5, turns=0),               # connected, said nothing
        call(datetime(2026, 12, 16, 19, 0, tzinfo=UTC), minutes=4),      # 00:30 on the 17th in IST
    ]
    s = store.day_stats(calls, IST, NOW)
    assert s == {"streak_days": 2, "today_minutes": 13.0,
                 "active_days_7d": [False, False, False, False, False, True, True]}
    assert store.day_stats(calls, ZoneInfo("UTC"), NOW)["today_minutes"] == 9.0


def test_call_seconds_is_capped_and_never_negative():
    t = NOW
    assert store.call_seconds({"started_at": t, "ended_at": t + timedelta(hours=5)}) == store.MAX_CALL_SECS
    assert store.call_seconds({"started_at": t, "ended_at": None, "last_turn_at": None}) == 0


def test_zone_falls_back_to_utc():
    assert store.zone("Not/AZone").key == "UTC" and store.zone(None).key == "UTC"
    assert store.zone("Asia/Kolkata").key == "Asia/Kolkata"


def test_recent_calls_are_newest_first_with_scores():
    calls = [call(NOW - timedelta(days=1), minutes=5, id="old"), call(NOW, minutes=2, id="new", mode="sprint")]
    turns = [{"call_id": "new", "fluency": None}, {"call_id": "old", "fluency": None}]
    mistakes = [{"call_id": "old", "type": "tense", "impact": "high"}]
    out = store.recent_calls(calls, turns, mistakes)
    assert [c["id"] for c in out] == ["new", "old"]
    assert out[0]["mode"] == "sprint" and out[0]["duration_s"] == 120 and out[0]["overall_score"] == 100
    assert out[1]["overall_score"] < 100


# ---------------------------------------------------------------- scorecard
def fl(words=20, wpm=120, fillers=0, pauses=0, selfcorr=0):
    return {"fluency": {"words": words, "words_per_minute": wpm, "fillers": fillers, "pause_count": pauses,
                        "self_corrections": selfcorr}}


def test_score_call_clean_call_scores_100():
    s = scorecard.score_call([fl(), fl()], [])
    assert s == {"grammar": 100, "fluency": 100, "clarity": 100, "vocabulary": 100, "overall": 100, "sentences": 2}


def test_score_call_weights_mistakes_by_impact_and_type():
    turns = [fl(), fl()]
    mistakes = [{"type": "tense", "impact": "high"}, {"type": "article", "impact": "low"},
                {"type": "word_choice", "impact": "medium"}, {"type": "hindi_word", "impact": "medium"}]
    s = scorecard.score_call(turns, mistakes)
    assert s["grammar"] == 70            # (3 + 1) / 2 sentences x 15 = 30 off
    assert s["vocabulary"] == 78         # (2 + 2 x 0.5) / 2 x 15 = 22.5 off
    assert s["clarity"] == 80            # 1 high x 30 / 2 + 2 medium x 5 / 2 = 20 off
    assert s["overall"] == round((70 + 100 + 80 + 78) / 4)


def test_score_call_fluency_pace_and_smoothness():
    assert scorecard.pace_score(130) == 100 and scorecard.pace_score(60) == 40 and scorecard.pace_score(400) == 40
    slow_and_hesitant = scorecard.score_call([fl(words=10, wpm=60, fillers=2, pauses=2)], [])
    assert slow_and_hesitant["fluency"] == round(0.5 * 40 + 0.5 * (100 - 4 * 20 - 8 * 2))


def test_score_call_without_turns_or_timings():
    assert scorecard.score_call([], [])["overall"] is None
    s = scorecard.score_call([{"fluency": None}], [])
    assert s["fluency"] is None and s["overall"] == 100


def test_short_answers_lower_clarity():
    assert scorecard.score_call([fl(words=3)], [])["clarity"] == 85


# ---------------------------------------------------------------- report
def test_build_report_orders_turns_and_attaches_mistakes():
    c = {"id": "c1", "started_at": NOW, "ended_at": NOW + timedelta(minutes=3), "scenario": "tech_standup",
         "level": "intermediate", "mode": "mission", "topic": None,
         "summary": {"repeated": [{"original": "since 2 years", "corrected": "for 2 years"}]}}
    turns = [{"turn_no": 2, "transcript": "b", "verbatim": "", "corrected": "B.", "natural_version": "B!",
              "fluency": fl(wpm=100)["fluency"], "tutor_reply": "Nice."},
             {"turn_no": 1, "transcript": "a", "verbatim": "I go yesterday", "corrected": "I went yesterday.",
              "natural_version": "I went there yesterday.", "fluency": fl(wpm=140, fillers=1)["fluency"],
              "tutor_reply": None}]
    mistakes = [{"turn_no": 1, "original": "go", "corrected": "went", "type": "tense", "rule": "past tense",
                 "impact": "low", "explanation": "Kal ki baat hai, toh 'went'."},
                {"turn_no": 1, "original": "yesterday", "corrected": "yesterday", "type": "other", "rule": "",
                 "impact": "high", "explanation": "x"}]
    r = store.build_report(c, turns, mistakes)
    assert [t["turn_no"] for t in r["turns"]] == [1, 2]
    assert r["turns"][0]["said"] == "I go yesterday" and r["turns"][1]["said"] == "b"   # verbatim, else stream text
    assert [m["impact"] for m in r["turns"][0]["mistakes"]] == ["high", "low"]         # most harmful first
    assert r["turns"][0]["mistakes"][1]["explanation_hinglish"].startswith("Kal")
    assert r["turns"][0]["tutor_reply"] == "" and r["turns"][1]["tutor_reply"] == "Nice."
    assert r["call"]["duration_s"] == 180 and r["call"]["mode"] == "mission"
    assert r["stats"] == {"avg_wpm": 120, "fillers": 1, "words": 40, "mistakes": 2}
    assert r["scores"]["sentences"] == 2 and r["repeated"][0]["corrected"] == "for 2 years"


def test_report_endpoint_is_private_and_404s(monkeypatch):
    client = TestClient(main.app)
    monkeypatch.setattr(auth, "current_user", lambda cookies: None)
    assert client.get("/api/calls/abc/report").status_code == 401
    signed_in(monkeypatch)
    asked = {}
    monkeypatch.setattr(store, "call_report", lambda uid, cid: asked.update(uid=uid, cid=cid) or None)
    assert client.get("/api/calls/not-mine/report").status_code == 404
    assert asked == {"uid": "u1", "cid": "not-mine"}
    monkeypatch.setattr(store, "call_report", lambda uid, cid: {"call": {"id": cid}})
    assert client.get("/api/calls/c9/report").json() == {"call": {"id": "c9"}}


def test_call_report_rejects_non_uuid_without_touching_the_db():
    assert store.call_report("u1", "../etc") is None


def test_progress_passes_the_time_zone(monkeypatch):
    signed_in(monkeypatch)
    seen = {}
    monkeypatch.setattr(store, "progress", lambda uid, tz=None: seen.update(uid=uid, tz=tz) or {"calls": 0})
    body = TestClient(main.app).get("/api/progress?tz=Asia/Kolkata").json()
    assert seen == {"uid": "u1", "tz": "Asia/Kolkata"} and body["user"]["name"] == "Asha Rao"


# ---------------------------------------------------------------- call options and prompts
def test_normalize_call_options_cleans_input_and_uses_profile():
    profile = {"topics": ["Cricket", "Food", "Startups"], "level": "advanced"}
    o = tutor.normalize_call_options({"scenario": "nope", "mode": "weird", "topic": " IPL\n auction\x00 " * 9,
                                      "practice": ["a", "b", "c", "d", 5]}, profile)
    assert o["scenario"] == "free_talk" and o["mode"] == "free" and o["level"] == "advanced"
    assert len(o["topic"]) <= tutor.TOPIC_MAX and "\n" not in o["topic"] and "\x00" not in o["topic"]
    assert o["practice"] == ["a", "b", "c"] and o["interests"] == ["Cricket", "Food", "Startups"]
    assert o["prompt"] is None


def test_normalize_call_options_modes():
    sprint = tutor.normalize_call_options({"mode": "sprint", "topic": "Travel", "prompt": "Describe a trip."})
    assert sprint["mode"] == "sprint" and sprint["prompt"] == "Describe a trip."
    assert tutor.normalize_call_options({"mode": "mission", "scenario": "office"})["mode"] == "free"
    m = tutor.normalize_call_options({"mode": "mission", "scenario": "cafe_order", "level": "beginner"})
    assert (m["mode"], m["scenario"], m["level"]) == ("mission", "cafe_order", "beginner")
    again = tutor.normalize_call_options(tutor.normalize_call_options({}, {"topics": ["Food", "Cricket", "Tech"]}))
    assert again["interests"] == ["Food", "Cricket", "Tech"]                      # idempotent


def test_reply_prompt_sections_for_each_mode():
    free = tutor.reply_prompt(mode="free", topic="Cricket", interests=["Food", "Cricket", "Travel"])
    assert "likes talking about: Food, Cricket, Travel" in free and "focus topic: Cricket" in free
    sprint = tutor.reply_prompt(mode="sprint", topic="Travel", prompt="Describe your best trip.")
    assert "SPRINT MODE" in sprint and "Describe your best trip." in sprint and "Never" in sprint
    mission = tutor.reply_prompt("salary_negotiation", mode="mission")
    assert "MISSION: Salary and role negotiation" in mission and "expected salary" in mission
    assert "TOPICS" not in tutor.reply_prompt() and "MISSION" not in tutor.reply_prompt()


def test_every_mission_is_a_scenario_with_three_objectives():
    for key, m in tutor.MISSIONS.items():
        assert key in tutor.SCENARIOS and len(m["objectives"]) == 3


def test_greeting_depends_on_mode():
    assert bot.greeting("sprint") != bot.greeting("free") and "sprint prompt" in bot.greeting("sprint")
    assert "mission" in bot.greeting("mission") and bot.greeting("whatever") == bot.GREETING


# ---------------------------------------------------------------- tutor replies per turn
def test_session_keeps_the_tutors_reply_for_each_learner_turn(monkeypatch):
    async def send(msg):
        return None

    async def noop(*args, **kwargs):
        return None

    async def run():
        s = CallSession(send=send)
        s.add_assistant("Hello! How was your day?")          # greeting: belongs to no learner turn
        monkeypatch.setattr(s, "_feedback", noop)
        s.on_user_turn("I go to office", b"", 16000)
        s.add_assistant("Oh, you went to the office?")
        s.add_assistant("What did you do there?")
        await s.drain(timeout=1)
        return s

    assert asyncio.run(run()).replies == {1: "Oh, you went to the office? What did you do there?"}


def test_tutor_choice_is_checked_and_named_in_the_prompt():
    from backend.app import tutors
    assert tutor.normalize_call_options({"tutor": "george"})["tutor"] == "george"
    assert tutor.normalize_call_options({"tutor": "hacker"})["tutor"] == tutors.DEFAULT_TUTOR
    assert "your name is George" in tutor.reply_prompt(tutor="george")
    assert "your name is" not in tutor.reply_prompt()
