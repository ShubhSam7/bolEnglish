"""ElevenLabs Scribe for feedback speech-to-text (HTTP mocked; no network)."""
import httpx
import pytest

from backend.app import asr, config

# Shape of a real scribe_v3 response (R12), trimmed: words, spacing and an audio event.
SCRIBE_JSON = {
    "language_code": "eng", "language_probability": 0.99, "audio_duration_secs": 4.2,
    "text": "Since three months, umm, I am learning English.",
    "words": [
        {"text": "Since", "start": 0.12, "end": 0.42, "type": "word"},
        {"text": " ", "start": 0.42, "end": 0.5, "type": "spacing"},
        {"text": "three", "start": 0.5, "end": 0.72, "type": "word"},
        {"text": " ", "start": 0.72, "end": 0.75, "type": "spacing"},
        {"text": "months,", "start": 0.75, "end": 1.1, "type": "word"},
        {"text": "(cough)", "start": 1.1, "end": 1.3, "type": "audio_event"},
        {"text": "umm,", "start": 2.2, "end": 2.5, "type": "word"},          # 1.1 s gap: a pause
        {"text": "I", "start": 2.6, "end": 2.7, "type": "word"},
        {"text": "am", "start": 2.75, "end": 2.9, "type": "word"},
        {"text": "learning", "start": 2.95, "end": 3.4, "type": "word"},
        {"text": "English.", "start": 3.45, "end": 3.9, "type": "word"},
    ],
}


@pytest.fixture
def wav(tmp_path):
    p = tmp_path / "turn.wav"
    p.write_bytes(b"RIFF....WAVE")
    return str(p)


def test_parse_scribe_keeps_the_verbatim_text_and_times_only_real_words():
    out = asr.parse_scribe(SCRIBE_JSON)
    assert out["text"] == "Since three months, umm, I am learning English."
    assert out["language"] == "eng"
    f = out["fluency"]
    assert f["words"] == 8 and f["fillers"] == 1 and f["pause_count"] == 1
    assert f["words_per_minute"] == round(8 / (3.9 - 0.12) * 60)


def test_fluency_is_the_same_whether_words_come_from_scribe_or_whisper():
    words = [asr.Word("I", 0.0, 0.2), asr.Word("go-", 0.3, 0.5), asr.Word("I", 0.9, 1.0), asr.Word("went", 1.1, 1.4)]
    seg = type("Seg", (), {"words": words})()
    assert asr.fluency_from_words(words, "I go- I went") == asr.fluency_metrics([seg], "I go- I went")
    assert asr.fluency_from_words([], "")["words"] == 0


def test_engine_choice(monkeypatch):
    monkeypatch.setattr(config, "FEEDBACK_STT", "auto")
    assert asr.engine() == "whisper"                      # no key
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "k")
    assert asr.engine() == "scribe"
    monkeypatch.setattr(config, "FEEDBACK_STT", "whisper")
    assert asr.engine() == "whisper"                      # forced, even with a key
    monkeypatch.setattr(config, "FEEDBACK_STT", "scribe")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    assert asr.engine() == "whisper"                      # scribe asked for, but no key


def test_scribe_request_is_verbatim_with_word_timings(monkeypatch, wav):
    sent = {}

    def fake_post(url, headers, data, files, timeout):
        sent.update(url=url, headers=headers, data=data, timeout=timeout)
        return httpx.Response(200, json=SCRIBE_JSON, request=httpx.Request("POST", url))

    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(config, "FEEDBACK_STT", "auto")
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(asr, "transcribe_whisper", lambda p: pytest.fail("Whisper must not run"))
    out = asr.transcribe(wav)
    assert out["text"].startswith("Since three months")
    assert sent["url"] == asr.SCRIBE_URL and sent["headers"] == {"xi-api-key": "k"}
    assert sent["data"]["model_id"] == config.ELEVENLABS_STT_MODEL
    assert sent["data"]["language_code"] == "en" and sent["data"]["timestamps_granularity"] == "word"
    assert "no_verbatim" not in sent["data"]               # verbatim is Scribe's default


@pytest.mark.parametrize("failure", [
    lambda url, **kw: httpx.Response(401, json={"detail": "invalid key"}, request=httpx.Request("POST", url)),
    lambda url, **kw: httpx.Response(429, json={"detail": "quota_exceeded"}, request=httpx.Request("POST", url)),
    lambda url, **kw: (_ for _ in ()).throw(httpx.ReadTimeout("timed out")),
])
def test_any_scribe_failure_falls_back_to_whisper_when_enabled(monkeypatch, wav, failure):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(config, "FEEDBACK_STT", "auto")
    monkeypatch.setattr(config, "WHISPER_FALLBACK", True)
    monkeypatch.setattr(httpx, "post", failure)
    monkeypatch.setattr(asr, "transcribe_whisper", lambda p: {"text": "from whisper", "fluency": {}})
    assert asr.transcribe(wav)["text"] == "from whisper"


def test_scribe_failure_without_fallback_raises_and_never_loads_whisper(monkeypatch, wav):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(config, "FEEDBACK_STT", "auto")
    monkeypatch.setattr(config, "WHISPER_FALLBACK", False)
    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(429, request=httpx.Request("POST", url)))
    monkeypatch.setattr(asr, "transcribe_whisper", lambda p: pytest.fail("Whisper must not run"))
    with pytest.raises(httpx.HTTPStatusError):
        asr.transcribe(wav)


def test_feedback_stt_whisper_never_calls_scribe(monkeypatch, wav):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(config, "FEEDBACK_STT", "whisper")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("Scribe must not be called"))
    monkeypatch.setattr(asr, "transcribe_whisper", lambda p: {"text": "w", "fluency": {}})
    assert asr.transcribe(wav)["text"] == "w"


def test_importing_asr_does_not_load_whisper():
    import subprocess
    import sys
    code = "import sys; import backend.app.asr; print('faster_whisper' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=config.__file__.rsplit(
        "/backend/", 1)[0], check=True)
    assert out.stdout.strip() == "False"
