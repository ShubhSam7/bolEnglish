"""Deterministic post-call scores (0-100) from a call's stored turns and mistakes. No LLM: the same call
always gets the same scorecard, and every number can be explained from the transcript.

Inputs
  turns:    [{"fluency": {words, words_per_minute, pause_count, fillers, self_corrections} | None}, ...]
  mistakes: [{"type": ..., "impact": "high" | "medium" | "low"}, ...]

Pillars (each clamped to 0-100; "per sentence" = per analysed learner turn)
  grammar     100 - 15 x weighted grammar issues per sentence (tense, article, preposition, grammar)
  vocabulary  100 - 15 x weighted word issues per sentence (word choice, unnatural phrasing; a Hindi word
              counts half: asking for the English word is allowed, but it is still a gap)
  fluency     half pace (100 between 100 and 160 words/min, lower outside), half smoothness
              (100 - 4 per filler per 100 words - 8 per long pause per sentence - 5 per self-correction
              per sentence); None when no turn has timing data
  clarity     100 - 30 per high-impact mistake per sentence (could be misunderstood) - 5 per medium one,
              - 15 when answers average under 5 words
  overall     mean of the pillars that have a value
Impact weights: high 3, medium 2, low 1 (an "other" mistake counts towards clarity only).
"""
from __future__ import annotations

GRAMMAR_TYPES = {"grammar", "tense", "article", "preposition", "subject_verb_agreement", "word_order", "plural",
                 "pronoun", "missing_word"}
VOCAB_TYPES = {"word_choice", "unnatural_phrasing", "literal_translation", "hindi_word"}
IMPACT_WEIGHT = {"high": 3, "medium": 2, "low": 1}

PACE_LOW, PACE_HIGH = 100, 160        # comfortable conversational speed, words per minute


def _clamp(x: float) -> int:
    return int(round(max(0.0, min(100.0, x))))


def pace_score(wpm: float) -> float:
    """100 inside the comfortable band; 1.5 points off per wpm below it, 1.2 per wpm above (floor 40)."""
    if wpm < PACE_LOW:
        return max(0.0, 100 - (PACE_LOW - wpm) * 1.5)
    if wpm > PACE_HIGH:
        return max(40.0, 100 - (wpm - PACE_HIGH) * 1.2)
    return 100.0


def _weighted(mistakes: list[dict], types: set[str], half: set[str] = frozenset()) -> float:
    total = 0.0
    for m in mistakes:
        t = m.get("type", "other")
        if t in types:
            w = IMPACT_WEIGHT.get(m.get("impact"), 2)
            total += w * (0.5 if t in half else 1.0)
    return total


def score_call(turns: list[dict], mistakes: list[dict]) -> dict:
    """{"grammar", "fluency", "clarity", "vocabulary", "overall"} as ints (or None), plus the counts behind them."""
    n = len(turns)
    empty = {"grammar": None, "fluency": None, "clarity": None, "vocabulary": None, "overall": None,
             "sentences": 0}
    if n == 0:
        return empty

    grammar = _clamp(100 - 15 * _weighted(mistakes, GRAMMAR_TYPES) / n)
    vocabulary = _clamp(100 - 15 * _weighted(mistakes, VOCAB_TYPES, half={"hindi_word"}) / n)

    fl = [t["fluency"] for t in turns if t.get("fluency")]
    fluency = None
    avg_words = None
    if fl:
        words = sum(f.get("words", 0) for f in fl)
        avg_words = words / len(fl)
        wpm_values = [f.get("words_per_minute", 0) for f in fl if f.get("words_per_minute")]
        pace = pace_score(sum(wpm_values) / len(wpm_values)) if wpm_values else 50.0
        fillers_per_100 = 100 * sum(f.get("fillers", 0) for f in fl) / max(words, 1)
        pauses = sum(f.get("pause_count", 0) for f in fl) / len(fl)
        selfcorr = sum(f.get("self_corrections", 0) for f in fl) / len(fl)
        smooth = _clamp(100 - 4 * fillers_per_100 - 8 * pauses - 5 * selfcorr)
        fluency = _clamp(0.5 * pace + 0.5 * smooth)

    high = sum(1 for m in mistakes if m.get("impact") == "high")
    medium = sum(1 for m in mistakes if m.get("impact", "medium") == "medium")
    short = 15 if avg_words is not None and avg_words < 5 else 0
    clarity = _clamp(100 - 30 * high / n - 5 * medium / n - short)

    pillars = [v for v in (grammar, fluency, clarity, vocabulary) if v is not None]
    return {"grammar": grammar, "fluency": fluency, "clarity": clarity, "vocabulary": vocabulary,
            "overall": _clamp(sum(pillars) / len(pillars)), "sentences": n}
