"""Which outside services the app uses, decided from settings in one place, so logs say exactly what runs.

`describe()` is logged at startup and at the start of every call, e.g.
    services: live STT=Sarvam realtime (verbatim) | reply LLM=groq openai/gpt-oss-120b -> backup gemini ... |
              TTS=Sarvam bulbul:v3 (priya) | feedback STT=ElevenLabs scribe_v3 (Whisper small if it fails) |
              feedback LLM=groq openai/gpt-oss-120b (Gemini ... on 429)
Per sentence, asr.transcribe and llm log which one actually answered (fallbacks included).
"""
from __future__ import annotations

import os

from . import asr, config, llm


def gemini_key() -> str | None:
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")


def reply_providers() -> list[str]:
    """Reply models in failover order: the configured one (config.CALL_LLM_PROVIDER) first, then the
    other one as a backup if its key is set."""
    keys = {"groq": config.GROQ_API_KEY, "gemini": gemini_key()}
    order = [config.CALL_LLM_PROVIDER, *(p for p in keys if p != config.CALL_LLM_PROVIDER)]
    return [p for p in order if keys.get(p)]


def reply_model(provider: str) -> str:
    return {"groq": config.GROQ_MODEL, "gemini": config.GEMINI_CALL_MODEL}.get(provider, "?")


def feedback_stt() -> str:
    if asr.engine() == "scribe":
        backup = f" (Whisper {config.WHISPER_MODEL} if it fails)" if config.WHISPER_FALLBACK else " (no fallback)"
        return f"ElevenLabs {config.ELEVENLABS_STT_MODEL}{backup}"
    return f"Whisper {config.WHISPER_MODEL} (local)"


def _call_provider(setting: str) -> str:
    """"elevenlabs" or "sarvam" for the call's live STT or TTS (auto = ElevenLabs when its key is set)."""
    if setting in ("elevenlabs", "sarvam"):
        return setting
    return "elevenlabs" if config.ELEVENLABS_API_KEY else "sarvam"


def call_stt() -> str:
    return _call_provider(config.CALL_STT)


def call_tts() -> str:
    return _call_provider(config.CALL_TTS)


def live_stt_text() -> str:
    if call_stt() == "elevenlabs":
        return f"ElevenLabs {config.ELEVENLABS_REALTIME_MODEL}"
    return f"Sarvam realtime ({config.SARVAM_STT_MODE})"


def tts_text() -> str:
    if call_tts() == "elevenlabs":
        return f"ElevenLabs {config.ELEVENLABS_TTS_MODEL} (tutor's voice)"
    return f"Sarvam {config.SARVAM_TTS_MODEL} ({config.SARVAM_TTS_VOICE})"


def feedback_llm() -> str:
    try:
        p = llm.provider()
    except llm.LLMError:
        return "none configured"
    model = {"groq": config.GROQ_FEEDBACK_MODEL, "gemini": llm.GEMINI_MODEL, "ollama": llm.OLLAMA_MODEL}.get(p, "?")
    backup = f" (Gemini {llm.GEMINI_MODEL} on 429)" if p == "groq" and gemini_key() else ""
    return f"{p} {model}{backup}"


def describe() -> str:
    chain = " -> backup ".join(f"{p} {reply_model(p)}" for p in reply_providers()) or "none configured"
    return (f"live STT={live_stt_text()} | reply LLM={chain} | TTS={tts_text()} | "
            f"feedback STT={feedback_stt()} | feedback LLM={feedback_llm()}")
