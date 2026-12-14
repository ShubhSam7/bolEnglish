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

# Always hesitation sounds.
FILLERS = {"um", "umm", "uh", "uhh", "hmm", "er", "matlab", "yaar"}
# Real words that are only fillers in some positions ("so" starting a turn, "like" repeated).
SOFT_FILLERS = {"so", "like", "actually", "basically", "na"}
PAUSE_SECS = 0.7          # a gap longer than this between words is a hesitation pause
RESTART_SECS = 1.5        # a repeat within this window counts as a self-correction
RESTART_PAUSE_SECS = 0.3  # a changed restart ("I go... I went") needs at least this pause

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
    words = [w for s in segments for w in (s.words or [])]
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
