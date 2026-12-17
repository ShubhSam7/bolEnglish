"""The tutors a learner can talk to: a name, a speaking style and an ElevenLabs voice each.

The frontend shows the same tutors (frontend/src/lib/tutors.ts: same ids); keep them in sync. Voice ids are
voices this account's ElevenLabs key can use (checked with GET /v2/voices on 2026-12-17, research log R15).
With CALL_TTS=sarvam the call uses the Sarvam voice instead and only the name and style apply.
"""
from __future__ import annotations

TUTORS: dict[str, dict] = {
    "avani": {"name": "Avani", "voice_id": "WTnybLRChAQj0OBHYZg4", "accent": "Indian English",
              "style": "warm, patient and encouraging"},
    "alice": {"name": "Alice", "voice_id": "Xb7hH8MSUJpSbSDYk0k2", "accent": "British English",
              "style": "clear and precise, like a good teacher"},
    "chris": {"name": "Chris", "voice_id": "iP95p4xoKVk53GoZ742B", "accent": "American English",
              "style": "relaxed, friendly and down-to-earth"},
    "george": {"name": "George", "voice_id": "JBFqnCBsd6RMkjVDRZzb", "accent": "British English",
               "style": "calm and curious, a good storyteller"},
}
DEFAULT_TUTOR = "avani"


def get(tutor_id: str | None) -> dict:
    """The tutor with this id, or the default one."""
    return {"id": tutor_id, **TUTORS[tutor_id]} if tutor_id in TUTORS else {"id": DEFAULT_TUTOR,
                                                                           **TUTORS[DEFAULT_TUTOR]}


def persona_line(tutor_id: str | None) -> str:
    """One line for the reply prompt: who the tutor is (in missions they still play the mission's role)."""
    t = get(tutor_id)
    return f"\n\nYOU: your name is {t['name']}; you are {t['style']}. Speak natural {t['accent']}."
