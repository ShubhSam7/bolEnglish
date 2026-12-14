"""p50/p95 call latency over recent calls, from `calls.latency` in Neon (written at the end of each call).

    python .claude/research/scripts/latency_report.py [DAYS]      # default 7

Per call: turns measured and p50/p95 of the total (learner silent -> tutor's first sound). Overall: p50/p95 of
each part over every measured turn: end-of-turn wait (eot), STT, LLM first token, TTS first audio, total.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from backend.app import db  # noqa: E402
from backend.call.latency import percentile  # noqa: E402

PARTS = ("eot_ms", "stt_ms", "llm_ttfb_ms", "tts_ttfb_ms", "total_ms")


def main() -> None:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    with db.connect() as conn:
        rows = conn.execute("select id, started_at, scenario, latency from calls where latency is not null "
                            "and started_at >= now() - %s * interval '1 day' order by started_at", (days,)).fetchall()
    if not rows:
        print(f"No calls with latency in the last {days} days.")
        return
    turns = []
    print(f"{'started':16} {'scenario':14} {'turns':>5} {'p50 ms':>7} {'p95 ms':>7}")
    for r in rows:
        lat = r["latency"]
        turns += lat.get("turns", [])
        print(f"{r['started_at']:%Y-%m-%d %H:%M} {r['scenario']:14} {lat.get('n', 0):>5} "
              f"{lat.get('total_p50_ms') or '-':>7} {lat.get('total_p95_ms') or '-':>7}")
    print(f"\nAll {len(turns)} turns in {len(rows)} calls:")
    for part in PARTS:
        vals = [t.get(part) for t in turns]
        print(f"  {part:12} p50 {percentile(vals, 50) or '-':>6}   p95 {percentile(vals, 95) or '-':>6}")


if __name__ == "__main__":
    main()
