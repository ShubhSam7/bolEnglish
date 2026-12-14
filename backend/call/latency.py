"""Per-turn latency: from the learner falling silent to the tutor's first sound.

Pipecat's UserBotLatencyObserver reports one LatencyBreakdown per learner turn (with enable_metrics on). We keep
a small record per turn and, at the end of the call, p50/p95 for the `calls.latency` column, so "does the call
stay around a second?" is a number, not a guess (`.claude/research/scripts/latency_report.py`).

Pure functions, no Pipecat imports: `latency_record` reads any object shaped like a LatencyBreakdown.
"""
from __future__ import annotations

import math


def _ms(secs: float | None) -> int | None:
    return None if secs is None else round(secs * 1000)


def _ttfb(breakdown, kind: str) -> int | None:
    """First TTFB from a `<kind>Service` processor ("STT", "LLM", "TTS"). Matching on "TTS" alone would also hit
    "SarvamRealtimeSTTService" (S-TTS-ervice), hence the suffix."""
    for t in getattr(breakdown, "ttfb", None) or []:
        if f"{kind}Service" in t.processor:
            return _ms(t.duration_secs)
    return None


def latency_record(turn: int, breakdown) -> dict | None:
    """{turn, total_ms, eot_ms, stt_ms, llm_ttfb_ms, tts_ttfb_ms} for a learner turn; None for the greeting
    (measured from the client connecting, not from the learner falling silent)."""
    if str(getattr(breakdown, "measured_from", "") or "") == "client_connected":
        return None
    return {
        "turn": turn,
        "total_ms": _ms(breakdown.total_secs),
        "eot_ms": _ms(getattr(breakdown, "user_turn_secs", None)),   # silence -> turn released (VAD + smart-turn)
        "stt_ms": _ttfb(breakdown, "STT"),
        "llm_ttfb_ms": _ttfb(breakdown, "LLM"),
        "tts_ttfb_ms": _ttfb(breakdown, "TTS"),
    }


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (p in 0-100) of the non-None values; None if there are none."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    rank = max(1, math.ceil(p / 100 * len(vals)))
    return vals[rank - 1]


def latency_summary(records: list[dict]) -> dict | None:
    """What `calls.latency` stores: the per-turn records plus p50/p95 of each part."""
    if not records:
        return None
    out: dict = {"turns": records, "n": len(records)}
    for key in ("total_ms", "eot_ms", "stt_ms", "llm_ttfb_ms", "tts_ttfb_ms"):
        vals = [r.get(key) for r in records]
        out[key.replace("_ms", "_p50_ms")] = percentile(vals, 50)
        out[key.replace("_ms", "_p95_ms")] = percentile(vals, 95)
    return out
