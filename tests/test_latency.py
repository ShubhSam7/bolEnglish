"""Per-turn latency records and p50/p95 math (no Pipecat pipeline needed)."""
from types import SimpleNamespace as NS

from backend.call.latency import latency_record, latency_summary, percentile


def breakdown(total, measured_from="user_silence", eot=0.3, ttfb=(("SarvamRealtimeSTTService#0", 0.12),
              ("GroqLLMService#0", 0.45), ("SarvamTTSService#0", 0.33))):
    return NS(total_secs=total, measured_from=measured_from, user_turn_secs=eot,
              ttfb=[NS(processor=p, duration_secs=d) for p, d in ttfb])


def test_percentile_is_nearest_rank():
    vals = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
    assert percentile(vals, 50) == 500
    assert percentile(vals, 95) == 1000
    assert percentile([800], 95) == 800
    assert percentile([None, 300, None, 100], 50) == 100          # Nones ignored
    assert percentile([], 50) is None and percentile([None], 95) is None


def test_record_reads_each_part_and_skips_the_greeting():
    r = latency_record(3, breakdown(1.234))
    assert r == {"turn": 3, "total_ms": 1234, "eot_ms": 300, "stt_ms": 120, "llm_ttfb_ms": 450, "tts_ttfb_ms": 330}
    assert latency_record(0, breakdown(2.0, measured_from="client_connected")) is None
    assert latency_record(1, breakdown(1.0, ttfb=()))["llm_ttfb_ms"] is None


def test_summary_has_p50_p95_per_part():
    recs = [latency_record(i, breakdown(t)) for i, t in enumerate([0.9, 1.0, 1.1, 1.2, 3.0], start=1)]
    s = latency_summary(recs)
    assert s["n"] == 5 and s["turns"] == recs
    assert s["total_p50_ms"] == 1100 and s["total_p95_ms"] == 3000
    assert s["llm_ttfb_p50_ms"] == 450
    assert latency_summary([]) is None
