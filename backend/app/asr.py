"""Speech-to-text with faster-whisper, plus simple fluency metrics.

Important for a language tutor: we want a VERBATIM transcript (mistakes, "umm",
Hindi words included). Whisper likes to "clean up" speech, which would hide the
very errors we want to correct. The initial_prompt below nudges it to keep them.
Fine-tuning on verbatim Indian-English data (Phase 3) fixes this properly.
"""
import re
from functools import lru_cache

from faster_whisper import WhisperModel

from . import config

VERBATIM_PROMPT = (
    "Umm, so yesterday I go to office and, uh, matlab, the meeting was "
    "very much long. Basically I am having two doubts only."
)

FILLERS = {"um", "umm", "uh", "uhh", "hmm", "matlab", "basically", "actually",
           "like", "so", "na", "yaar", "you know"}


@lru_cache(maxsize=1)
def get_model() -> WhisperModel:
    # Downloads the model on first use (~460 MB for "small"), then caches it.
    return WhisperModel(config.WHISPER_MODEL, device=config.WHISPER_DEVICE,
                        compute_type=config.WHISPER_COMPUTE_TYPE)


def transcribe(audio_path: str) -> dict:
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


def fluency_metrics(segments, text: str) -> dict:
    words = [w for s in segments for w in (s.words or [])]
    if not words:
        return {"words": 0, "words_per_minute": 0, "pause_count": 0, "fillers": 0}
    speaking_secs = max(words[-1].end - words[0].start, 0.1)
    # A gap of > 0.7 s between words counts as a hesitation pause.
    pauses = sum(1 for a, b in zip(words, words[1:], strict=False) if b.start - a.end > 0.7)
    tokens = re.findall(r"[a-zA-Z']+", text.lower())
    fillers = sum(1 for t in tokens if t in FILLERS)
    return {
        "words": len(tokens),
        "words_per_minute": round(len(tokens) / speaking_secs * 60),
        "pause_count": pauses,
        "fillers": fillers,
    }
