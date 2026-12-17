"""Fast/slow loop prompts and mistake ranking (LLM mocked)."""
from backend.app import llm, tutor
from backend.app.tutor import Mistake, TurnFeedback


def m(orig, impact):
    return Mistake(original=orig, corrected="x", type="grammar", explanation_hinglish="y", impact=impact)


def test_rank_mistakes_puts_high_impact_first_and_is_stable():
    ranked = tutor.rank_mistakes([m("a", "low"), m("b", "high"), m("c", "medium"), m("d", "high")])
    assert [x.original for x in ranked] == ["b", "d", "c", "a"]


def test_impact_defaults_to_medium_for_old_payloads():
    assert Mistake(original="a", corrected="b", type="article", explanation_hinglish="c").impact == "medium"


def test_analyze_turn_uses_feedback_schema_and_ranks(monkeypatch):
    seen = {}

    def fake(system, messages, schema):
        seen.update(system=system, messages=messages, schema=schema)
        return TurnFeedback(corrected_sentence="c", natural_version="n",
                            mistakes=[m("low one", "low"), m("high one", "high")])

    monkeypatch.setattr(llm, "structured", fake)
    fb = tutor.analyze_turn([{"role": "assistant", "content": "Hi!"}], "since 2 years i am here", "office")
    assert seen["schema"] is TurnFeedback
    assert seen["messages"][-1] == {"role": "user", "content": "since 2 years i am here"}
    assert tutor.SCENARIOS["office"] in seen["system"]
    assert [x.original for x in fb.mistakes] == ["high one", "low one"]


def test_reply_prompt_has_natural_flow_rule_level_and_practice():
    p = tutor.reply_prompt("restaurant", "beginner", ["since 2 years -> for 2 years"])
    assert "Natural Flow" in p and "never repeat the learner's whole sentence" in p
    assert "makes their meaning unclear" in p and "never" in p and "more than one per reply" in p
    assert "By the way, we say" in p and "A1-A2" in p and "for 2 years" in p
    assert tutor.SCENARIOS["restaurant"] in p
    assert "often makes" not in tutor.reply_prompt()


def test_gemini_generate_switches_to_fallback_on_503_without_waiting(monkeypatch):
    from google.genai import errors

    calls = []

    class Models:
        def generate_content(self, model, **kw):
            calls.append(model)
            if model == "busy":
                raise errors.ServerError(503, {"error": {"message": "high demand"}})
            return "ok"

    client = type("C", (), {"models": Models()})()
    monkeypatch.setattr(llm.time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("waited")))
    assert llm.gemini_generate(client, model="busy", fallback="lite", contents="x") == "ok"
    assert calls == ["busy", "lite"]


def test_analyze_turn_lists_known_rules_in_prompt(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "structured", lambda system, messages, schema: seen.update(system=system)
                        or TurnFeedback(corrected_sentence="c", natural_version="n", mistakes=[]))
    tutor.analyze_turn([], "hi", known_rules=["for + duration, not since"])
    assert "reuse one exactly" in seen["system"] and "for + duration, not since" in seen["system"]
    tutor.analyze_turn([], "hi")
    assert "reuse one exactly" not in seen["system"]


def test_mistakes_section_lists_top_mistakes_for_the_reply_model():
    assert "none yet" in tutor.mistakes_section([])
    sec = tutor.mistakes_section([
        {"original": "since two years", "corrected": "for two years", "type": "preposition",
         "rule": "for + duration, not since", "count": 2},
        {"original": "go", "corrected": "went", "type": "tense", "rule": "", "count": 1},
    ])
    assert 'said "since two years" -> say "for two years" (for + duration, not since, 2 times)' in sec
    assert 'said "go" -> say "went" (tense)' in sec


def test_reply_prompt_tells_tutor_to_answer_mistake_questions():
    p = tutor.reply_prompt()
    assert "MISTAKES SO FAR" in p and "Never say you cannot see their mistakes" in p


def test_reply_prompt_recasts_as_you_and_never_invents_improvement():
    p = tutor.reply_prompt()
    assert 'as "you"' in p and "you've been learning English for three months" in p
    assert 'marks that mistake "improving"' in p and "too early to tell" in p


def test_structured_falls_back_to_gemini_once_on_groq_429(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    used = []

    def groq_429(system, messages, schema):
        used.append("groq")
        raise llm.LLMError("Groq rate limit reached - wait a minute.", 429)

    def gemini_ok(system, messages, schema):
        used.append("gemini")
        return TurnFeedback(corrected_sentence="c", natural_version="n", mistakes=[])

    monkeypatch.setattr(llm, "_groq", groq_429)
    monkeypatch.setattr(llm, "_gemini", gemini_ok)
    assert llm.real_structured("s", [{"role": "user", "content": "hi"}], TurnFeedback).corrected_sentence == "c"
    assert used == ["groq", "gemini"]


def test_structured_raises_groq_errors_that_are_not_rate_limits(monkeypatch):
    import pytest
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_groq", lambda *a: (_ for _ in ()).throw(llm.LLMError("bad key", 500)))
    monkeypatch.setattr(llm, "_gemini", lambda *a: (_ for _ in ()).throw(AssertionError("no fallback")))
    with pytest.raises(llm.LLMError, match="bad key"):
        llm.real_structured("s", [{"role": "user", "content": "hi"}], TurnFeedback)
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setattr(llm, "_groq", lambda *a: (_ for _ in ()).throw(llm.LLMError("rate", 429)))
    with pytest.raises(llm.LLMError, match="rate"):                  # no Gemini key: nothing to fall back to
        llm.real_structured("s", [{"role": "user", "content": "hi"}], TurnFeedback)


def test_call_system_prompt_adds_the_drill_section_only_while_a_drill_is_on():
    base = tutor.reply_prompt()
    top = [{"original": "since two years", "corrected": "for two years", "type": "preposition", "count": 2}]
    plain = tutor.call_system_prompt(base, top)
    assert plain == base + tutor.mistakes_section(top) and "DRILL" not in plain
    drilled = tutor.call_system_prompt(base, top, "for three months")
    assert drilled.startswith(plain) and "DRILL" in drilled
    assert '"for three months"' in drilled and "Never ask them to repeat it again" in drilled
    assert tutor.drill_section(None) == ""
