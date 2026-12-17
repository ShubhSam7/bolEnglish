"""Speech-to-text for learner turns, plus simple fluency metrics.

Important for a language tutor: we want a VERBATIM transcript (mistakes, "umm",
Hindi words included), since a tidied transcript hides the very errors we correct.

`transcribe(path)` picks the engine (FEEDBACK_STT):
  - ElevenLabs Scribe (default when ELEVENLABS_API_KEY is set): hosted, ~1.5 s, verbatim by default,
    word timings. It kept "Since three months…" word for word where Sarvam dropped "Since" (R8, R12).
  - faster-whisper (local): the fallback when there is no key or a Scribe request fails. The
    initial_prompt nudges it to keep mistakes. It is imported lazily, so a Scribe-only server never
    loads or downloads the model.
Both feed the same fluency metrics (`fluency_from_words`).
"""
import mimetypes
import os
import re
import time
from functools import lru_cache
from typing import NamedTuple

from loguru import logger

from . import config

SCRIBE_URL = "https://api.elevenlabs.io/v1/speech-to-text"

VERBATIM_PROMPT = (
    "Umm, so yesterday I go to office and, uh, matlab, the meeting was "
    "very much long. Basically I am having two doubts only."
)

# Always hesitation sounds.
FILLERS = {"um", "umm", "uh", "uhh", "hmm", "er", "matlab", "yaar"}
# Real words that are only fillers in some positions ("so" starting a turn, "like" repeated).
SOFT_FILLERS = {"so", "like", "actually", "basically", "na"}
PAUSE_SECS = 0.7          # a gap longer than this between words is a hesitation pause
RESTART_SECS = 1.5        # a repeat within this window counts as a self-correction
RESTART_PAUSE_SECS = 0.3  # a changed restart ("I go... I went") needs at least this pause

class Word(NamedTuple):
    """One timed word, the shape fluency metrics need (faster-whisper's Word has the same fields)."""
    word: str
    start: float
    end: float


@lru_cache(maxsize=1)
def get_model():
    # Imported here so a Scribe-only server never loads faster-whisper or its weights.
    from faster_whisper import WhisperModel
    # Downloads the model on first use (~460 MB for "small"), then caches it.
    return WhisperModel(config.WHISPER_MODEL, device=config.WHISPER_DEVICE,
                        compute_type=config.WHISPER_COMPUTE_TYPE)


def engine() -> str:
    """Which speech-to-text `transcribe` uses: "scribe" or "whisper"."""
    mode = (config.FEEDBACK_STT or "auto").lower()
    if mode in ("auto", "scribe") and config.ELEVENLABS_API_KEY:
        return "scribe"
    if mode == "scribe":
        logger.warning("FEEDBACK_STT=scribe but ELEVENLABS_API_KEY is not set; using Whisper")
    return "whisper"


_scribe_failed_before = False


def transcribe(audio_path: str) -> dict:
    """{"text", "language", "fluency"} for one recorded turn. A failed Scribe request falls back to
    Whisper for that turn (warned once per process, so a spent quota doesn't flood the log)."""
    global _scribe_failed_before
    t0 = time.perf_counter()
    used = f"whisper {config.WHISPER_MODEL}"
    if engine() == "scribe":
        try:
            result = transcribe_scribe(audio_path)
            _log_stt(f"elevenlabs {config.ELEVENLABS_STT_MODEL}", t0, result)
            return result
        except Exception as e:  # noqa: BLE001 - any Scribe failure: 401, 429/quota, timeout, bad JSON
            if not config.WHISPER_FALLBACK:
                logger.warning(f"ElevenLabs Scribe failed ({e}); no Whisper fallback (WHISPER_FALLBACK is off)")
                raise
            if not _scribe_failed_before:
                logger.warning(f"ElevenLabs Scribe failed ({e}); using Whisper for this turn")
                _scribe_failed_before = True
            used += " (fallback: Scribe failed)"
            t0 = time.perf_counter()
    result = transcribe_whisper(audio_path)
    _log_stt(used, t0, result)
    return result


def _log_stt(engine_used: str, t0: float, result: dict) -> None:
    """One line per transcribed turn, so the logs show which speech-to-text actually ran."""
    words = (result.get("fluency") or {}).get("words", 0)
    logger.info(f"feedback STT: {engine_used} in {time.perf_counter() - t0:.2f}s ({words} words)")


def transcribe_scribe(audio_path: str) -> dict:
    import httpx

    with open(audio_path, "rb") as f:
        resp = httpx.post(
            SCRIBE_URL, headers={"xi-api-key": config.ELEVENLABS_API_KEY},
            # Verbatim is Scribe's default (no_verbatim is left unset): fillers and false starts stay.
            data={"model_id": config.ELEVENLABS_STT_MODEL, "language_code": "en",
                  "timestamps_granularity": "word", "tag_audio_events": "false"},
            files={"file": (os.path.basename(audio_path), f,
                            mimetypes.guess_type(audio_path)[0] or "application/octet-stream")},
            timeout=config.SCRIBE_TIMEOUT_SECS)
    resp.raise_for_status()
    return parse_scribe(resp.json())


def parse_scribe(data: dict) -> dict:
    """Scribe's JSON -> our transcript dict. Only `type == "word"` items are words; spacing and
    audio events are skipped."""
    words = [Word(w["text"], float(w["start"]), float(w["end"])) for w in data.get("words") or []
             if w.get("type") == "word" and w.get("start") is not None and w.get("end") is not None]
    text = (data.get("text") or "").strip()
    return {"text": text, "language": data.get("language_code"), "fluency": fluency_from_words(words, text)}


def transcribe_whisper(audio_path: str) -> dict:
    segments, info = get_model().transcribe(
        audio_path,
        language=config.ASR_LANGUAGE,
        initial_prompt=VERBATIM_PROMPT,
        vad_filter=True,          # skip silence
        word_timestamps=True,     # needed for speaking-rate / pause metrics
        condition_on_previous_text=False,
    )
    segments = list(segments)
    text = " ".join(s.text.strip() for s in segments).strip()
    return {"text": text, "language": info.language,
            "fluency": fluency_metrics(segments, text)}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z']+", text.lower())


def count_fillers(text: str) -> int:
    """Hesitation sounds always count; soft fillers count only at the start of a clause
    (turn start or after , . ? !) or when said twice in a row ("like like")."""
    n = len(re.findall(r"\byou know\b", text.lower()))
    for clause in re.split(r"[,.?!;]+", text.lower()):
        toks = _tokens(clause)
        for i, t in enumerate(toks):
            if t in FILLERS:
                n += 1
            elif t in SOFT_FILLERS and (i == 0 or toks[i - 1] == t):
                n += 1
    return n


def count_self_corrections(words) -> int:
    """Restarts such as "the the", "I go I go", or "I go- I went" / "I go... I went".
    An exact repeat (1 or 2 words) always counts. A 2-word restart whose second word changed
    counts only after a cut-off ("go-") or a pause of RESTART_PAUSE_SECS, so "I think I can"
    is not a correction. `words` need .word, .start, .end (faster-whisper Word)."""
    toks = [(re.sub(r"[^a-z']", "", w.word.lower()), w.word.strip().endswith("-"), w.start, w.end)
            for w in words]
    toks = [t for t in toks if t[0] and t[0] not in FILLERS]
    n, i = 0, 0
    while i < len(toks) - 1:
        hit = 0
        for size in (2, 1):   # prefer the longer restart so "I go I went" counts once
            if i + 2 * size > len(toks):
                continue
            a, b = toks[i:i + size], toks[i + size:i + 2 * size]
            gap = b[0][2] - a[-1][3]
            if gap > RESTART_SECS:
                continue
            same = [t[0] for t in a] == [t[0] for t in b]
            changed = (size == 2 and a[0][0] == b[0][0] and a[1][0] != b[1][0]
                       and (a[1][1] or gap >= RESTART_PAUSE_SECS))
            if same or changed:
                hit = size
                break
        if hit:
            n += 1
            i += 2 * hit
        else:
            i += 1
    return n


def fluency_metrics(segments, text: str, pause_secs: float = PAUSE_SECS) -> dict:
    """Fluency from Whisper segments (their words carry timings)."""
    return fluency_from_words([w for s in segments for w in (s.words or [])], text, pause_secs)


def fluency_from_words(words, text: str, pause_secs: float = PAUSE_SECS) -> dict:
    """Speaking rate, pauses, fillers and self-corrections. `words` need .word, .start, .end."""
    if not words:
        return {"words": 0, "words_per_minute": 0, "pause_count": 0, "fillers": 0,
                "self_corrections": 0}
    speaking_secs = max(words[-1].end - words[0].start, 0.1)
    pauses = sum(1 for a, b in zip(words, words[1:], strict=False) if b.start - a.end > pause_secs)
    tokens = _tokens(text)
    return {
        "words": len(tokens),
        "words_per_minute": round(len(tokens) / speaking_secs * 60),
        "pause_count": pauses,
        "fillers": count_fillers(text),
        "self_corrections": count_self_corrections(words),
    }
