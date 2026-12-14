"""Slow feedback loop of a call: runs in the background and sends ranked cards (no network)."""
import asyncio

from backend.app import asr, llm, tutor
from backend.app.tutor import Mistake, TurnFeedback
from backend.call.session import AudioRing, CallSession

RATE = 16000
ONE_SEC = b"\x00\x00" * RATE


def mistake(orig, impact):
    return Mistake(original=orig, corrected="c", type="tense", explanation_hinglish="e", impact=impact)


def fake_feedback(seen):
    def analyze(history, text, scenario, known_rules=None):
        seen.append((history, text, scenario))
        return TurnFeedback(corrected_sentence="Yesterday I went to the office.",
                            natural_version="I went to the office yesterday.",
                            mistakes=tutor.rank_mistakes(
                                [mistake("a", "low"), mistake("b", "high"), mistake("c", "medium")]))
    return analyze


def test_turn_produces_card_with_top_two_and_whisper_text(monkeypatch):
    seen, sent = [], []
    monkeypatch.setattr(tutor, "analyze_turn", fake_feedback(seen))
    monkeypatch.setattr(asr, "transcribe", lambda path: {
        "text": "umm yesterday I go to office", "fluency": {"words": 6, "self_corrections": 0}})

    async def run():
        async def send(msg):
            sent.append(msg)
        s = CallSession(send=send, scenario="office")
        s.add_assistant("Hi! How was your day?")
        task = s.on_user_turn("yesterday I go to office", ONE_SEC * 2, RATE)
        await task
        return s

    s = asyncio.run(run())
    card = sent[0]
    assert card["type"] == "feedback_card" and card["turn"] == 1
    assert card["verbatim"] == "umm yesterday I go to office"
    assert [m["original"] for m in card["top"]] == ["b", "c"]          # top 2 by impact
    assert len(card["mistakes"]) == 3                                   # all kept for the report
    # feedback sees the earlier context and the Whisper text, not the turn itself as history
    history, text, scenario = seen[0]
    assert history == [{"role": "assistant", "content": "Hi! How was your day?"}]
    assert text == "umm yesterday I go to office" and scenario == "office"
    assert s.cards == [card]
    assert s.history[-1] == {"role": "user", "content": "yesterday I go to office"}


def test_short_audio_skips_whisper_and_uses_stt_text(monkeypatch):
    seen, sent = [], []
    monkeypatch.setattr(tutor, "analyze_turn", fake_feedback(seen))
    monkeypatch.setattr(asr, "transcribe", lambda path: (_ for _ in ()).throw(AssertionError("no")))

    async def run():
        async def send(msg):
            sent.append(msg)
        await CallSession(send=send).on_user_turn("hello", b"\x00\x00" * (RATE // 10), RATE)

    asyncio.run(run())
    assert seen[0][1] == "hello" and sent[0]["fluency"] is None


def test_llm_error_becomes_error_card_and_empty_text_is_ignored(monkeypatch):
    sent = []
    monkeypatch.setattr(asr, "transcribe", lambda path: {"text": "hi", "fluency": {}})

    def boom(*a):
        raise llm.LLMError("quota")
    monkeypatch.setattr(tutor, "analyze_turn", boom)

    async def run():
        async def send(msg):
            sent.append(msg)
        s = CallSession(send=send)
        assert s.on_user_turn("   ", ONE_SEC, RATE) is None
        await s.on_user_turn("hi there", ONE_SEC, RATE)
        return s

    s = asyncio.run(run())
    assert sent[0]["type"] == "feedback_error" and "quota" in sent[0]["error"]
    assert s.cards == []


def test_audio_ring_slices_by_time_and_drops_old_audio():
    ring = AudioRing(max_secs=10)
    for t in range(15):
        ring.add(bytes([t]) * 2, RATE, now=float(t))
    pcm, rate = ring.slice(11.0, 13.0)
    assert pcm == bytes([11, 11, 12, 12, 13, 13]) and rate == RATE
    assert ring.chunks[0][0] == 4.0
    assert ring.slice(100, 200) == (b"", 16000)


def m_dict(orig, corrected, type_="tense", impact="medium", rule=""):
    return {"original": orig, "corrected": corrected, "type": type_, "explanation_hinglish": "e",
            "impact": impact, "rule": rule}


def run_turns(monkeypatch, per_turn_mistakes, fluency=None):
    """Feed turns through a session with canned feedback; return (session, sent, repeats)."""
    queue = list(per_turn_mistakes)
    monkeypatch.setattr(asr, "transcribe", lambda path: {"text": "t", "fluency": fluency or {}})
    monkeypatch.setattr(tutor, "analyze_turn", lambda h, text, sc, rules=None: TurnFeedback(
        corrected_sentence="c", natural_version="n", mistakes=[Mistake(**m) for m in queue.pop(0)]))
    sent, repeats = [], []

    async def go():
        async def send(msg):
            sent.append(msg)

        async def on_repeat(m):
            repeats.append(m)
        s = CallSession(send=send, on_repeat=on_repeat)
        for i in range(len(per_turn_mistakes)):
            s.on_user_turn(f"turn {i}", ONE_SEC, RATE)
            await s.drain()
        return s

    return asyncio.run(go()), sent, repeats


def test_repeated_mistake_nudges_once_and_others_do_not(monkeypatch):
    since = m_dict("since two years", "for two years")
    s, _, repeats = run_turns(monkeypatch, [
        [since, m_dict("go", "went")],
        [m_dict("Since 2 years", "For two years.")],     # same fix, different wording/punctuation
        [since],                                            # third time: no second nudge
        [m_dict("matlab", "meaning", "hindi_word"), m_dict("matlab", "meaning", "hindi_word")],
    ])
    assert [r["corrected"] for r in repeats] == ["For two years."]
    assert sorted(s.mistake_counts.values()) == [1, 3]   # "for two years" x3, "went" x1


def test_summary_ranks_by_count_then_impact_and_totals_fluency(monkeypatch):
    s, _, _ = run_turns(monkeypatch, [
        [m_dict("since two years", "for two years"), m_dict("he don't", "he doesn't", "grammar", "high")],
        [m_dict("since 2 years", "for two years")],
        [],
    ], fluency={"words_per_minute": 120, "pause_count": 1, "fillers": 2, "self_corrections": 0})
    summ = s.summary()
    assert summ["type"] == "call_summary" and summ["turns"] == 3
    assert [(m["corrected"], m["count"]) for m in summ["top_mistakes"]] == [("for two years", 2), ("he doesn't", 1)]
    assert summ["fluency"] == {"avg_words_per_minute": 120, "pause_count": 3, "fillers": 6, "self_corrections": 0}
    assert summ["sentences"][2]["ok"] is True
    assert summ["repeated"] == [{"original": "since 2 years", "corrected": "for two years"}]


def test_drain_waits_for_feedback_still_running(monkeypatch):
    monkeypatch.setattr(asr, "transcribe", lambda path: {"text": "t", "fluency": {}})

    def slow(h, text, sc, rules=None):
        import time
        time.sleep(0.3)
        return TurnFeedback(corrected_sentence="c", natural_version="n", mistakes=[])
    monkeypatch.setattr(tutor, "analyze_turn", slow)

    async def go():
        async def send(msg):
            pass
        s = CallSession(send=send)
        s.on_user_turn("hello there", ONE_SEC, RATE)
        assert s.summary()["turns"] == 0
        await s.drain(timeout=5)
        return s.summary()["turns"]

    assert asyncio.run(go()) == 1


def test_repeat_uses_rule_name_across_different_sentences(monkeypatch):
    rule = "for + duration, not since"
    s, _, repeats = run_turns(monkeypatch, [
        [m_dict("since two years I am working", "I have been working for two years", rule=rule)],
        [m_dict("since 3 months I am learning", "I have been learning for 3 months",
                rule="For + duration, not since.")],
    ])
    assert len(repeats) == 1 and s.known_rules() == [rule, "For + duration, not since."]


def test_known_rules_are_passed_to_the_feedback_model(monkeypatch):
    got = []
    monkeypatch.setattr(asr, "transcribe", lambda path: {"text": "t", "fluency": {}})

    def analyze(h, text, sc, known_rules=None):
        got.append(list(known_rules or []))
        return TurnFeedback(corrected_sentence="c", natural_version="n",
                            mistakes=[Mistake(**m_dict("a", "b", rule="past tense for yesterday"))])
    monkeypatch.setattr(tutor, "analyze_turn", analyze)

    async def go():
        async def send(msg):
            pass
        s = CallSession(send=send)
        for _ in range(2):
            s.on_user_turn("hello there", ONE_SEC, RATE)
            await s.drain()
    asyncio.run(go())
    assert got == [[], ["past tense for yesterday"]]


def test_only_one_nudge_per_turn_others_wait_for_next_repeat(monkeypatch):
    since = m_dict("since two years", "for two years", rule="since vs for")
    cont = m_dict("I am working", "I have been working", rule="present perfect continuous")
    s, _, repeats = run_turns(monkeypatch, [[since, cont], [since, cont], [cont]])
    assert [r["rule"] for r in repeats] == ["since vs for", "present perfect continuous"]


def test_rule_names_that_vary_still_match_and_duplicates_count_once(monkeypatch):
    def prep(orig, rule):
        return m_dict(orig, "for ...", "preposition", rule=rule)
    s, _, repeats = run_turns(monkeypatch, [
        [prep("Since two years", "since + duration, not for")],
        [prep("Since three months", "since + duration"), prep("Since three months", "since + duration")],
        [prep("interesting for me", "interesting + to, not for"),
         prep("interesting for me", "interesting + to, not for")],
    ])
    assert [r["original"] for r in repeats] == ["Since three months"]       # turn 2 repeats turn 1
    summ = s.summary()
    assert [(m["rule"], m["count"]) for m in summ["top_mistakes"]] == [
        ("since + duration, not for", 2), ("interesting + to, not for", 1)]


def test_same_pattern_needs_same_type():
    from backend.call.session import same_pattern
    a = m_dict("x", "y", "preposition", rule="since vs for")
    assert same_pattern(a, m_dict("x", "y", "preposition", rule="for vs since"))
    assert not same_pattern(a, m_dict("x", "y", "tense", rule="since vs for"))
    assert not same_pattern(a, m_dict("x", "y", "preposition", rule="interesting + to, not for"))


def test_trim_messages_keeps_recent_turns_and_starts_on_a_user_message():
    from backend.call.session import trim_messages
    msgs = [{"role": "user", "content": "greet"}]
    for i in range(10):
        msgs += [{"role": "assistant", "content": f"a{i}"}, {"role": "user", "content": f"u{i}"}]
    assert trim_messages(msgs[:5], keep=16) == msgs[:5]          # short calls untouched
    out = trim_messages(msgs, keep=6)
    assert out[0]["role"] == "user" and out[-1] == msgs[-1] and len(out) <= 6
    sig = object()                                              # provider-specific message stays in place
    out = trim_messages([*msgs[:-2], sig, *msgs[-2:]], keep=4)
    assert out == [msgs[-3], sig, *msgs[-2:]]                    # u8, signature, a9, u9
