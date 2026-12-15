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
    d = services.describe()
    assert "live STT=Sarvam realtime" in d and "TTS=Sarvam" in d
    assert f"reply LLM=groq {config.GROQ_MODEL} -> backup gemini {config.GEMINI_CALL_MODEL}" in d
    assert f"feedback STT=ElevenLabs {config.ELEVENLABS_STT_MODEL} (Whisper" in d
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

    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(429, request=httpx.Request("POST", url)))
    monkeypatch.setattr(asr, "transcribe_whisper", lambda p: {"text": "w", "fluency": {"words": 1}})
    asr.transcribe(str(wav))
    assert any("feedback STT: whisper" in m and "fallback: Scribe failed" in m for m in logs)
