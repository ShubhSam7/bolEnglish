"""The English tutor: grammar feedback + a conversational reply, as structured JSON.

Two loops (see docs/ARCHITECTURE.md):
  - fast loop: `reply_prompt()` drives a short streamed reply with at most one recast;
  - slow loop: `analyze_turn()` returns ranked corrections as JSON, in the background.
`get_feedback()` is the original one-call version (feedback + reply), still used by the
text / hold-to-talk page and the terminal prototype.
In Phase 4 `analyze_turn` is replaced by our own fine-tuned model; keep its shape stable.
"""
from typing import Literal

from pydantic import BaseModel, Field

from . import llm, tutors

SYSTEM_PROMPT = """You are a friendly spoken-English tutor for Indian learners whose \
first language is Hindi. Learners may speak English, Hinglish (Hindi + English mixed, \
in Roman script), or make mistakes typical of Hindi speakers: missing articles, \
"I am having", "since 2 years", "do one thing", "revert back", wrong tense, \
"he don't", word-for-word translations from Hindi.

The input is a speech transcript, so ignore punctuation and capitalisation; do \
not count fillers like "umm" as grammar mistakes.

For every learner turn:
1. List each real mistake (grammar, word choice, unnatural phrasing). Explain it \
in short, simple Hinglish (Roman script), like a supportive elder sibling.
2. Give the fully corrected sentence, and a more natural way a fluent speaker \
would say it.
3. If they used Hindi words, show the English for them.
4. Then continue the conversation: reply in simple English (1-3 short sentences) \
and end with a question so they keep speaking. Match their level.

If there are no mistakes, say so with an empty list and praise them briefly.
Current practice scenario: {scenario}"""

SCENARIOS = {
    "free_talk": "Casual chat about the learner's day, hobbies and plans.",
    "job_interview": "You are an HR interviewer at an IT company in Bengaluru.",
    "office": "You are a colleague; discuss a project deadline and a leave request.",
    "restaurant": "You are a waiter at a cafe; take the learner's order.",
    "tech_standup": "You are the team lead running a short daily stand-up at a software company.",
    "salary_negotiation": "You are an HR manager discussing the role and salary offer with a candidate.",
    "cafe_order": "You are a friendly barista at a busy cafe in Mumbai.",
}

# Roleplay missions: a scenario plus concrete objectives the tutor steers the call through.
# The frontend shows the same objectives (frontend/src/lib/practice.ts MISSIONS); keep the keys in sync.
MISSIONS = {
    "tech_standup": {
        "title": "Tech stand-up update",
        "objectives": ["say what you finished yesterday", "say what you will work on today",
                       "mention one blocker and ask for help"],
    },
    "salary_negotiation": {
        "title": "Salary and role negotiation",
        "objectives": ["ask about the role's responsibilities", "state your expected salary with one reason",
                       "politely ask for a better offer or a joining bonus"],
    },
    "cafe_order": {
        "title": "Ordering at a cafe",
        "objectives": ["order a drink and a snack", "ask for one change (less sugar, no ice...)",
                       "ask for the bill and pay"],
    },
}

CALL_MODES = ("free", "sprint", "mission")
TOPIC_MAX = 60
SPRINT_PROMPT_MAX = 200


Impact = Literal["high", "medium", "low"]
IMPACT_RANK = {"high": 0, "medium": 1, "low": 2}
CARD_LIMIT = 2   # corrections shown during the call; the report shows all of them


class Mistake(BaseModel):
    original: str = Field(description="The wrong words exactly as the learner said them")
    corrected: str
    type: Literal["grammar", "tense", "article", "preposition", "word_choice",
                  "hindi_word", "unnatural_phrasing", "other"]
    explanation_hinglish: str
    rule: str = Field(
        "",
        description="Short general name for the mistake pattern, lowercase, max 6 words, "
                    "e.g. 'for + duration, not since', 'past tense for yesterday', 'the before office'")
    impact: Impact = Field(
        "medium",
        description="high = a listener could misunderstand; medium = clearly wrong but understood; "
                    "low = small slip or only slightly unnatural")


class TutorReply(BaseModel):
    corrected_sentence: str
    natural_version: str = Field(description="How a fluent speaker would say it")
    mistakes: list[Mistake]
    reply: str = Field(description="The tutor's next conversational turn, in English")


class TurnFeedback(BaseModel):
    """Slow-loop analysis of one learner turn (no conversational reply)."""
    corrected_sentence: str
    natural_version: str = Field(description="How a fluent speaker would say it")
    mistakes: list[Mistake]


FEEDBACK_PROMPT = """You analyse one spoken turn from an Indian learner of English whose \
first language is Hindi. Learners may speak English, Hinglish (Roman script) or make mistakes \
typical of Hindi speakers: missing articles, "I am having", "since 2 years", "do one thing", \
"revert back", wrong tense, "he don't", word-for-word translations from Hindi.

The input is a speech transcript, so ignore punctuation and capitalisation; do not count \
fillers like "umm" or self-corrections as grammar mistakes. Do not mark Indian-English usage \
that is clear and natural as a mistake.

1. List each real mistake (grammar, word choice, unnatural phrasing) with the exact words \
said, the correction, a short simple Hinglish explanation (like a supportive elder sibling), \
and its impact on being understood.
2. If they used Hindi words, add each one as a `hindi_word` mistake with the English for it.
3. Give the fully corrected sentence, and a more natural way a fluent speaker would say it.
If there are no mistakes, return an empty list.
Earlier turns are context only; analyse only the last learner turn.
Give each mistake a short general `rule` name for its pattern (not tied to this sentence), so \
the same kind of mistake gets the same name every time.{known_rules}
Practice scenario: {scenario}"""

REPLY_PROMPT = """You are on a friendly voice call, helping an Indian learner practise \
spoken English. Their first language is Hindi. Keep the call flowing like a real conversation.

Rules:
- Reply in 1-2 short, natural spoken sentences, then ask one simple question.
- Never explain grammar and never list mistakes; another system shows those on screen.
- Natural Flow: another system logs every mistake silently and shows them after the call, so \
let small mistakes go and never repeat the learner's whole sentence back to them. Only when a \
mistake makes their meaning unclear, check that one phrase briefly inside a natural reply, never \
more than one per reply. Say it TO them, as "you" (I -> you, my -> your), never in their first \
person. Example: learner "Since three months I am learning English" -> you "Oh, you've been \
learning English for three months? What made you start?"
- The "say ..." forms in the sections below are the learner's own sentences; when you speak \
one back to them, turn "I" into "you".
- If the learner asks about their mistakes or how they are doing, answer from the MISTAKES \
SO FAR section below: clearly name up to three, most important first ("You said 'since two \
years'; we say 'for two years'."), in short spoken sentences, then encourage them and carry \
on. If the section says none yet, tell them so. Never say you cannot see their mistakes.
- If they ask about their progress, earlier calls or recurring mistakes, answer from the LEARNER \
HISTORY section: be specific (which mistake, how often, this week vs before) and say what still \
needs work, in two or three short spoken sentences, then carry on.
- Never say they improved, made progress or cut down a mistake unless LEARNER HISTORY marks that \
mistake "improving". Otherwise say honestly it is too early to tell; you may praise a sentence they \
just said correctly, but not as a trend.
- If your reply was just preceded by "By the way, we say ...", don't repeat that correction.
- If they ask why something is wrong, explain in one simple sentence, then carry on.
- If they ask how to say something in English ("isko English mein kya bolte hain", or use a \
Hindi word), give the English phrase in a few words, then carry on.
- Plain text only: no emoji, no markdown, no lists; this is read aloud.
- Learner level: {level}. Match their vocabulary and sentence length.
Scenario: {scenario}{practice}"""

LEVELS = {
    "beginner": "beginner (A1-A2): very short sentences and everyday words",
    "intermediate": "intermediate (B1-B2): normal everyday English",
    "advanced": "advanced (C1+): natural, idiomatic English",
}


def scenario_text(scenario: str) -> str:
    return SCENARIOS.get(scenario, SCENARIOS["free_talk"])


def _clean_text(value, limit: int) -> str:
    """User-supplied text for a prompt: one line, printable, at most `limit` characters."""
    if not isinstance(value, str):
        return ""
    text = " ".join("".join(ch for ch in value if ch.isprintable()).split())
    return text[:limit].strip()


def normalize_call_options(opts: dict | None, profile: dict | None = None) -> dict:
    """The browser's requestData for /api/offer, made safe: known scenario/level/mode, short topic and
    sprint prompt, at most 3 practice items. The learner's saved level and topics fill the gaps."""
    opts = opts if isinstance(opts, dict) else {}
    profile = profile or {}
    scenario = opts.get("scenario") if opts.get("scenario") in SCENARIOS else "free_talk"
    level = opts.get("level") if opts.get("level") in LEVELS else profile.get("level")
    level = level if level in LEVELS else "intermediate"
    mode = opts.get("mode") if opts.get("mode") in CALL_MODES else "free"
    if mode == "mission" and scenario not in MISSIONS:
        mode = "free"
    # The saved profile's topics; already-normalised options (re-checked by build_call) keep theirs.
    raw_interests = profile.get("topics") or opts.get("interests") or []
    interests = [t for t in (_clean_text(x, TOPIC_MAX) for x in raw_interests if isinstance(x, str)) if t][:5]
    return {
        "scenario": scenario, "level": level, "mode": mode,
        "topic": _clean_text(opts.get("topic"), TOPIC_MAX) or None,
        "prompt": (_clean_text(opts.get("prompt"), SPRINT_PROMPT_MAX) or None) if mode == "sprint" else None,
        "practice": [p for p in opts.get("practice", []) if isinstance(p, str)][:3]
        if isinstance(opts.get("practice"), list) else [],
        "interests": interests,
        "tutor": opts.get("tutor") if opts.get("tutor") in tutors.TUTORS else tutors.DEFAULT_TUTOR,
    }


def mode_section(mode: str = "free", scenario: str = "free_talk", topic: str | None = None,
                 prompt: str | None = None, interests: list[str] | None = None) -> str:
    """What kind of session this is: free talk on the learner's topics, a 60-second sprint, or a mission."""
    if mode == "sprint":
        task = prompt or (f"Talk for a minute about {topic}." if topic else "Talk for a minute about your day.")
        return ("\n\nSPRINT MODE: a 60-second impromptu speaking sprint. In your first message, give the prompt "
                f"in one sentence (\"{task}\") and tell them to speak for about a minute. After that, mostly "
                "listen: reply with a few words of encouragement or one short follow-up question. Never "
                "correct anything during the sprint.")
    if mode == "mission" and scenario in MISSIONS:
        m = MISSIONS[scenario]
        goals = "; ".join(f"{i}. {o}" for i, o in enumerate(m["objectives"], 1))
        return (f"\n\nMISSION: {m['title']}. Stay in your role. The learner's objectives: {goals}. Steer the "
                "conversation so each objective comes up naturally, one at a time. When all are done, say "
                "briefly that the mission is complete and praise one thing they did well.")
    parts = []
    if interests:
        parts.append("The learner likes talking about: " + ", ".join(interests) + ". Bring these up naturally.")
    if topic:
        parts.append(f"Today's focus topic: {topic}. Open with an easy question about it.")
    return ("\n\nTOPICS: " + " ".join(parts)) if parts else ""


def reply_prompt(scenario: str = "free_talk", level: str = "intermediate",
                 practice: list[str] | None = None, *, mode: str = "free", topic: str | None = None,
                 prompt: str | None = None, interests: list[str] | None = None, tutor: str | None = None) -> str:
    """System prompt for the fast conversation loop.
    practice: recurring mistakes from the learner's profile, e.g. ["since 2 years -> for 2 years"].
    mode/topic/prompt/interests: see normalize_call_options and mode_section."""
    extra = ""
    if practice:
        extra = ("\nThis learner often makes these mistakes; now and then steer the talk so they "
                 "get a natural chance to use the right form: " + "; ".join(practice))
    return REPLY_PROMPT.format(scenario=scenario_text(scenario),
                               level=LEVELS.get(level, LEVELS["intermediate"]), practice=extra) \
        + (tutors.persona_line(tutor) if tutor else "") + mode_section(mode, scenario, topic, prompt, interests)


TREND_TEXT = {"improving": "improving: none in the last 7 days", "still_frequent": "still frequent this week",
              "steady": "fewer this week", "new": "new this week"}


def history_section(history: dict | None, max_items: int = 6) -> str:
    """The learner's last 30 days for the reply model (from store.learner_history)."""
    if not history:
        return ""
    if not history.get("calls"):
        return "\n\nLEARNER HISTORY: this is their first call (nothing saved from the last 30 days)."
    lines = [f"\n\nLEARNER HISTORY (last {history['days']} days, before this call): {history['calls']} calls, "
             f"{history['sentences']} sentences analysed, {history['mistakes_total']} mistakes."]
    if history.get("patterns"):
        lines.append("Recurring mistakes (most frequent first):")
        for p in history["patterns"][:max_items]:
            lines.append(f"- said \"{p['original']}\" -> say \"{p['corrected']}\" ({p.get('rule') or p['type']}): "
                         f"{p['count']} times in {p['calls']} calls; last 7 days {p['recent']}, before {p['earlier']} "
                         f"({TREND_TEXT.get(p['trend'], p['trend'])})")
    if not any(p["trend"] == "improving" for p in history.get("patterns", [])):
        lines.append("No mistake is marked improving yet (that needs a mistake from more than 7 days ago "
                     "that has not come back this week), so do not say they have improved; it is too early to tell.")
    if history.get("wpm_first") and history.get("wpm_last"):
        lines.append(f"Speaking speed: {history['wpm_first']} wpm in their first call, "
                     f"{history['wpm_last']} in the latest.")
    return "\n".join(lines)


def practice_from_history(history: dict | None, limit: int = 3) -> list[str]:
    """Recurring mistakes worth steering towards this call: not yet improving, most frequent first."""
    if not history:
        return []
    picks = [p for p in history.get("patterns", []) if p["trend"] != "improving" and p["count"] >= 2]
    return [f"{p['original']} -> {p['corrected']}" for p in picks[:limit]]


def mistakes_section(top: list[dict], max_items: int = 8) -> str:
    """The call's mistakes so far for the reply model, so it can answer "what did I get wrong?".
    `top`: CallSession.summary()["top_mistakes"] (most frequent, then most harmful, first)."""
    if not top:
        return "\n\nMISTAKES SO FAR IN THIS CALL: none yet (feedback takes a few seconds per sentence)."
    lines = []
    for m in top[:max_items]:
        times = f", {m['count']} times" if m.get("count", 1) > 1 else ""
        lines.append(f"- said \"{m['original']}\" -> say \"{m['corrected']}\" ({m.get('rule') or m['type']}{times})")
    return "\n\nMISTAKES SO FAR IN THIS CALL (most important first):\n" + "\n".join(lines)


def drill_section(phrase: str | None) -> str:
    """One reply's instruction after the tutor asked the learner to say a corrected phrase (reminder.py)."""
    if not phrase:
        return ""
    return (f"\n\nDRILL: you just asked the learner to say \"{phrase}\" once. In this reply only: if their last "
            f"sentence says it (or nearly), praise them in two to four words (\"Perfect!\", \"Yes, exactly!\"), then "
            f"carry on with the conversation; if not, say \"{phrase}\" once more yourself, kindly, and carry on. "
            "Never ask them to repeat it again.")


def call_system_prompt(base: str, top_mistakes: list[dict], drill: str | None = None) -> str:
    """The reply model's system prompt during a call: base + MISTAKES SO FAR + the DRILL section if one is on."""
    return base + mistakes_section(top_mistakes) + drill_section(drill)


def rank_mistakes(mistakes: list[Mistake]) -> list[Mistake]:
    """Most harmful to understanding first; stable for equal impact."""
    return sorted(mistakes, key=lambda m: IMPACT_RANK.get(m.impact, 1))


def analyze_turn(history: list[dict], user_text: str, scenario: str = "free_talk",
                 known_rules: list[str] | None = None) -> TurnFeedback:
    """Slow-loop feedback for one turn. This is the seam Phase 4 replaces with our own model.
    known_rules: rule names already used in this call, so a repeated pattern reuses its name."""
    rules = ""
    if known_rules:
        rules = ("\nRule names already used in this call (reuse one exactly if it is the same "
                 "pattern): " + "; ".join(known_rules))
    fb = llm.structured(
        system=FEEDBACK_PROMPT.format(scenario=scenario_text(scenario), known_rules=rules),
        messages=[*history, {"role": "user", "content": user_text}],
        schema=TurnFeedback,
    )
    fb.mistakes = rank_mistakes(fb.mistakes)
    return fb


def get_feedback(history: list[dict], user_text: str, scenario: str = "free_talk") -> TutorReply:
    """history: earlier turns as [{"role": "user"|"assistant", "content": str}, ...]"""
    fb = llm.structured(
        system=SYSTEM_PROMPT.format(scenario=scenario_text(scenario)),
        messages=[*history, {"role": "user", "content": user_text}],
        schema=TutorReply,
    )
    fb.mistakes = rank_mistakes(fb.mistakes)
    return fb
