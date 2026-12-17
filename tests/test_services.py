"""The services log line and the per-turn speech-to-text log (what actually ran)."""
import httpx
import pytest
from loguru import logger

from backend.app import asr, config, services


@pytest.fixture
def logs():
    lines = []
    sink = logger.add(lambda m: lines.append(m.record["message"]), level="DEBUG")
    yield lines
    logger.remove(sink)


def test_describe_names_every_service_and_its_backup(monkeypatch):
    monkeypatch.setattr(config, "CALL_LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "g")
    monkeypatch.setenv("GROQ_API_KEY", "g")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "e")
    monkeypatch.setattr(config, "FEEDBACK_STT", "auto")
    monkeypatch.setattr(config, "CALL_STT", "auto")
    monkeypatch.setattr(config, "CALL_TTS", "auto")
    monkeypatch.setattr(config, "WHISPER_FALLBACK", False)
    d = services.describe()
    assert f"live STT=ElevenLabs {config.ELEVENLABS_REALTIME_MODEL}" in d
    assert f"TTS=ElevenLabs {config.ELEVENLABS_TTS_MODEL} (tutor's voice)" in d
    assert f"reply LLM=groq {config.GROQ_MODEL} -> backup gemini {config.GEMINI_CALL_MODEL}" in d
    assert f"feedback STT=ElevenLabs {config.ELEVENLABS_STT_MODEL} (no fallback)" in d
    assert "feedback LLM=groq" in d and "on 429" in d


def test_describe_without_scribe_key_says_local_whisper(monkeypatch):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    assert f"feedback STT=Whisper {config.WHISPER_MODEL} (local)" in services.describe()


def test_each_turn_logs_which_speech_to_text_ran(monkeypatch, tmp_path, logs):
    wav = tmp_path / "t.wav"
    wav.write_bytes(b"x")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(config, "FEEDBACK_STT", "auto")
    ok = {"text": "Since three months", "words": [{"text": "Since", "start": 0, "end": 0.3, "type": "word"}]}
    monkeypatch.setattr(httpx, "post",
                        lambda url, **kw: httpx.Response(200, json=ok, request=httpx.Request("POST", url)))
    asr.transcribe(str(wav))
    assert any(m.startswith(f"feedback STT: elevenlabs {config.ELEVENLABS_STT_MODEL} in ") for m in logs)

    monkeypatch.setattr(config, "WHISPER_FALLBACK", True)
    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(429, request=httpx.Request("POST", url)))
    monkeypatch.setattr(asr, "transcribe_whisper", lambda p: {"text": "w", "fluency": {"words": 1}})
    asr.transcribe(str(wav))
    assert any("feedback STT: whisper" in m and "fallback: Scribe failed" in m for m in logs)


def test_call_voice_providers_default_to_elevenlabs_and_can_be_forced(monkeypatch):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "e")
    monkeypatch.setattr(config, "CALL_STT", "auto")
    monkeypatch.setattr(config, "CALL_TTS", "sarvam")
    assert services.call_stt() == "elevenlabs" and services.call_tts() == "sarvam"
    assert "TTS=Sarvam" in services.describe()
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    monkeypatch.setattr(config, "CALL_TTS", "auto")
    assert services.call_stt() == "sarvam" and services.call_tts() == "sarvam"


def test_call_needs_the_keys_of_the_chosen_providers(monkeypatch):
    from backend.call import bot
    monkeypatch.setattr(config, "CALL_LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "g")
    monkeypatch.setattr(config, "CALL_STT", "elevenlabs")
    monkeypatch.setattr(config, "CALL_TTS", "elevenlabs")
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "e")
    bot.require_keys()                                           # Sarvam no longer needed
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    with pytest.raises(RuntimeError, match="ELEVENLABS_API_KEY"):
        bot.require_keys()


def test_tts_uses_the_chosen_tutors_elevenlabs_voice(monkeypatch):
    from backend.app import tutors
    from backend.call import bot
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "e")
    monkeypatch.setattr(config, "CALL_TTS", "elevenlabs")
    monkeypatch.setattr(config, "CALL_STT", "elevenlabs")
    tts = bot.make_tts("alice")
    assert type(tts).__name__ == "ElevenLabsTTSService"
    assert tts._settings.voice == tutors.TUTORS["alice"]["voice_id"]
    assert bot.make_tts("nobody")._settings.voice == tutors.TUTORS[tutors.DEFAULT_TUTOR]["voice_id"]
    assert type(bot.make_stt()).__name__ == "ElevenLabsRealtimeSTTService"
