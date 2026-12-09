"""ASR baseline: WER, CER and real-time factor for several Whisper sizes on the eval clips.

1. Get clips:   python scripts/fetch_yt_clips.py --from-sources 3 --target-clips 75
                (or record your own and add rows to eval/data/manifest.csv by hand)
2. Listen to each clip and fill `reference_text` in eval/data/manifest.csv with EXACTLY
   what was said - mistakes, fillers ("umm", "matlab") and Hindi words included.
   Rows with an empty reference_text are skipped.
3. Run:
       python eval/compute_wer.py                                  # small, medium, large-v3
       python eval/compute_wer.py --models small --limit 5         # quick check
       python eval/compute_wer.py --models path/to/finetuned-ct2   # Phase 3: your own model

Transcription goes through backend.app.asr.transcribe, exactly as the app does it
(verbatim prompt, VAD, int8). RTF = transcription time / audio length, measured after
a warm-up so model loading isn't counted; below 1.0 is faster than real time.
Results (gitignored) go to eval/results/: a summary JSON and a per-clip CSV.
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import jiwer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MANIFEST = ROOT / "eval" / "data" / "manifest.csv"
RESULTS = ROOT / "eval" / "results"
DEFAULT_MODELS = ["small", "medium", "large-v3"]


def normalize(s: str) -> str:
    """Lower-case, drop punctuation, keep apostrophes - so WER counts words, not formatting."""
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_rows(manifest: Path) -> tuple[list[dict], int, int]:
    """Rows that have audio and a reference; also returns (#no reference, #missing audio)."""
    if not manifest.exists():
        sys.exit(f"{manifest} not found - run scripts/fetch_yt_clips.py first.")
    with manifest.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    no_ref = [r for r in rows if not (r.get("reference_text") or "").strip()]
    with_ref = [r for r in rows if (r.get("reference_text") or "").strip()]
    missing = [r for r in with_ref if not (ROOT / r["audio_path"]).exists()]
    for r in missing:
        print(f"skip (audio missing): {r['audio_path']}")
    return [r for r in with_ref if r not in missing], len(no_ref), len(missing)


def score(refs: list[str], hyps: list[str]) -> tuple[float, float]:
    return jiwer.wer(refs, hyps), jiwer.cer(refs, hyps)


def run_model(model: str, rows: list[dict], compute_type: str, durations: dict[str, float]) -> tuple[dict, list[dict]]:
    from backend.app import asr, config

    config.WHISPER_MODEL, config.WHISPER_COMPUTE_TYPE = model, compute_type
    asr.get_model.cache_clear()
    t0 = time.perf_counter()
    asr.transcribe(str(ROOT / rows[0]["audio_path"]))          # warm-up: download + load model
    print(f"  loaded + warm-up in {time.perf_counter() - t0:.1f}s")

    per_clip, refs, hyps, secs = [], [], [], 0.0
    for r in rows:
        t = time.perf_counter()
        hyp = asr.transcribe(str(ROOT / r["audio_path"]))["text"]
        elapsed = time.perf_counter() - t
        secs += elapsed
        ref_n, hyp_n = normalize(r["reference_text"]), normalize(hyp)
        refs.append(ref_n)
        hyps.append(hyp_n)
        w, c = score([ref_n], [hyp_n])
        dur = durations[r["clip_id"]]
        per_clip.append({"model": model, "clip_id": r["clip_id"], "license_tier": r.get("license_tier", ""),
                         "speaker_id": r.get("speaker_id", ""), "duration_sec": round(dur, 2),
                         "wer": round(w, 4), "cer": round(c, 4), "rtf": round(elapsed / dur, 3),
                         "reference": r["reference_text"], "hypothesis": hyp})
        print(f"  {w:6.1%}  {r['clip_id']}")

    wer, cer = score(refs, hyps)
    by_tier = {}
    for tier in sorted({p["license_tier"] for p in per_clip}):
        idx = [i for i, p in enumerate(per_clip) if p["license_tier"] == tier]
        tier_wer, _ = score([refs[i] for i in idx], [hyps[i] for i in idx])
        by_tier[tier or "?"] = {"n": len(idx), "wer": round(tier_wer, 4)}
    audio_secs = sum(durations[r["clip_id"]] for r in rows)
    summary = {"model": model, "compute_type": compute_type, "n_clips": len(rows),
               "audio_minutes": round(audio_secs / 60, 1), "wer": round(wer, 4), "cer": round(cer, 4),
               "rtf": round(secs / audio_secs, 3), "wer_by_tier": by_tier}
    return summary, per_clip


def markdown_table(summaries: list[dict], machine: str) -> str:
    lines = ["| Model | WER | CER | RTF | Clips (min) | Machine |", "|---|---|---|---|---|---|"]
    for s in summaries:
        lines.append(f"| whisper-{s['model']} ({s['compute_type']}) | {s['wer']:.1%} | {s['cer']:.1%} | "
                     f"{s['rtf']:.2f} | {s['n_clips']} ({s['audio_minutes']}) | {machine} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="\n\n".join(__doc__.split("\n\n")[1:]))
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS,
                    help="Whisper sizes or paths to CTranslate2 models (default: small medium large-v3)")
    ap.add_argument("--compute-type", default="int8", help="faster-whisper compute type (default: int8)")
    ap.add_argument("--manifest", type=Path, default=MANIFEST, help="default: eval/data/manifest.csv")
    ap.add_argument("--limit", type=int, help="only the first N clips (quick check)")
    args = ap.parse_args(argv)

    rows, n_no_ref, n_missing = load_rows(args.manifest)
    if args.limit:
        rows = rows[:args.limit]
    print(f"{len(rows)} clips to score; skipped {n_no_ref} without reference_text, {n_missing} with missing audio")
    if not rows:
        sys.exit("Nothing to score: fill reference_text in the manifest first.")

    from faster_whisper.audio import decode_audio

    durations = {r["clip_id"]: len(decode_audio(str(ROOT / r["audio_path"]))) / 16_000 for r in rows}
    machine = f"{platform.machine()} {platform.system()} ({platform.processor() or 'cpu'})"
    summaries, all_clips = [], []
    for model in args.models:
        print(f"\n== {model} ({args.compute_type})")
        summary, per_clip = run_model(model, rows, args.compute_type, durations)
        print(f"  WER {summary['wer']:.1%}  CER {summary['cer']:.1%}  RTF {summary['rtf']:.2f}  "
              f"by tier {summary['wer_by_tier']}")
        summaries.append(summary)
        all_clips += per_clip

    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d_%H%M}"
    (RESULTS / f"baseline_{stamp}.json").write_text(json.dumps(
        {"date": stamp, "machine": machine, "manifest": str(args.manifest), "models": summaries}, indent=2))
    with (RESULTS / f"baseline_{stamp}_clips.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_clips[0]))
        w.writeheader()
        w.writerows(all_clips)
    print(f"\nSaved eval/results/baseline_{stamp}.json and baseline_{stamp}_clips.csv\n")
    print(markdown_table(summaries, machine))


if __name__ == "__main__":
    main()
