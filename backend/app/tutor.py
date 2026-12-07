"""The English tutor: grammar feedback + a conversational reply, as structured JSON.

For now this calls a hosted LLM (Gemini or Claude, see llm.py). In Phase 4 you'll replace `get_feedback`
with your own fine-tuned grammar-correction model and compare them on the same
eval set - keep this function's input/output shape stable so the swap is easy.
"""
from typing import Literal

from pydantic import BaseModel, Field

from . import config, llm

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
}


class Mistake(BaseModel):
    original: str = Field(description="The wrong words exactly as the learner said them")
    corrected: str
    type: Literal["grammar", "tense", "article", "preposition", "word_choice",
                  "hindi_word", "unnatural_phrasing", "other"]
    explanation_hinglish: str


class TutorReply(BaseModel):
    corrected_sentence: str
    natural_version: str = Field(description="How a fluent speaker would say it")
    mistakes: list[Mistake]
    reply: str = Field(description="The tutor's next conversational turn, in English")


def get_feedback(history: list[dict], user_text: str, scenario: str = "free_talk") -> TutorReply:
    """history: earlier turns as [{"role": "user"|"assistant", "content": str}, ...]"""
    return llm.structured(
        system=SYSTEM_PROMPT.format(scenario=SCENARIOS.get(scenario, SCENARIOS["free_talk"])),
        messages=[*history, {"role": "user", "content": user_text}],
        schema=TutorReply,
        effort=config.TUTOR_EFFORT,
    )
