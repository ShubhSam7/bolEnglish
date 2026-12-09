"""ASR baseline: WER, CER and real-time factor for several Whisper sizes on the eval clips.

1. Get clips:   python scripts/fetch_yt_clips.py --from-sources 3 --target-clips 75
                (or record your own and add rows to eval/data/manifest.csv by hand)
2. Listen to each clip and fill `reference_text` in eval/data/manifest.csv with EXACTLY
   what was said - mistakes, fillers ("umm", "matlab") and Hindi words included - and set
   `reference_source` to "human". To start from a machine draft instead of a blank:
       python eval/compute_wer.py --models large-v3-turbo --write-drafts
   writes drafts marked reference_source=draft:<model>. Drafts are NOT scored (a model
   graded against its own draft scores ~0% WER): correct each one by ear, then set "human".
   Rows with an empty reference_text or a draft reference are skipped.
   Bad clips (wrong language, music, junk) can be left out for good:
       python eval/compute_wer.py --exclude CLIP_ID [CLIP_ID ...] --reason "not English"
       python eval/compute_wer.py --restore CLIP_ID      # back in, as a draft to check again
3. Run:
       python eval/compute_wer.py                                  # small, medium, large-v3
       python eval/compute_wer.py --models small --limit 5         # quick check
       python eval/compute_wer.py --models path/to/finetuned-ct2   # Phase 3: your own model
       python eval/compute_wer.py --models large-v3-turbo --transcribe-only --limit 10
                                     # no references needed: speed + transcripts to inspect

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


def is_excluded(r: dict) -> bool:
    return (r.get("reference_source") or "").startswith("exclude")


def is_scorable(r: dict, include_drafts: bool = False) -> bool:
    """Has a reference that a human has checked (or a draft, if explicitly allowed); never an excluded clip."""
    if is_excluded(r) or not (r.get("reference_text") or "").strip():
        return False
    return include_drafts or not (r.get("reference_source") or "").startswith("draft")


def read_manifest(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields, rows = list(reader.fieldnames or []), list(reader)
    if "reference_source" not in fields:
        fields.append("reference_source")
    return fields, rows


def save_manifest(path: Path, fields: list[str], rows: list[dict]) -> None:
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def set_excluded(path: Path, clip_ids: list[str], exclude: bool, reason: str = "") -> list[str]:
    """Mark clips as excluded (never transcribed or scored) or restore them as drafts to re-check.

    The transcript text is kept either way. Returns the clip ids that were not found.
    """
    fields, rows = read_manifest(path)
    by_id = {r["clip_id"]: r for r in rows}
    for cid in clip_ids:
        r = by_id.get(cid)
        if r is None:
            continue
        if exclude:
            r["reference_source"] = "exclude" + (f":{reason.strip()}" if reason.strip() else "")
        elif is_excluded(r):
            r["reference_source"] = "draft:restored" if (r.get("reference_text") or "").strip() else ""
    save_manifest(path, fields, rows)
    return [c for c in clip_ids if c not in by_id]


def load_rows(manifest: Path, need_reference: bool = True,
              include_drafts: bool = False) -> tuple[list[dict], int, int]:
    """Rows that have audio (and a scorable reference, if needed); also returns (#not scorable, #missing audio)."""
    if not manifest.exists():
        sys.exit(f"{manifest} not found - run scripts/fetch_yt_clips.py first.")
    with manifest.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    no_ref = [r for r in rows if not is_scorable(r, include_drafts)]
    with_ref = [r for r in rows if is_scorable(r, include_drafts) or (not need_reference and not is_excluded(r))]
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


def transcribe_only(model: str, rows: list[dict], compute_type: str,
                    durations: dict[str, float]) -> tuple[dict, list[dict]]:
    """Speed + transcripts for clips that may have no reference yet (no WER possible)."""
    from backend.app import asr, config

    config.WHISPER_MODEL, config.WHISPER_COMPUTE_TYPE = model, compute_type
    asr.get_model.cache_clear()
    t0 = time.perf_counter()
    asr.transcribe(str(ROOT / rows[0]["audio_path"]))
    print(f"  loaded + warm-up in {time.perf_counter() - t0:.1f}s")
    out, secs = [], 0.0
    for r in rows:
        t = time.perf_counter()
        hyp = asr.transcribe(str(ROOT / r["audio_path"]))["text"]
        elapsed = time.perf_counter() - t
        secs += elapsed
        dur = durations[r["clip_id"]]
        out.append({"model": model, "clip_id": r["clip_id"], "license_tier": r.get("license_tier", ""),
                    "duration_sec": round(dur, 2), "rtf": round(elapsed / dur, 3),
                    "words": len(hyp.split()), "hypothesis": hyp})
        print(f"  RTF {elapsed / dur:5.2f}  {r['clip_id']}  {hyp[:70]}")
    audio_secs = sum(durations[r["clip_id"]] for r in rows)
    return {"model": model, "compute_type": compute_type, "n_clips": len(rows),
            "audio_minutes": round(audio_secs / 60, 1), "rtf": round(secs / audio_secs, 3)}, out


def write_drafts(args: argparse.Namespace) -> None:
    """Fill empty reference_text with a model's transcript, marked as an unchecked draft.

    Saves after every clip, so it can be stopped and re-run (done clips are skipped).
    """
    from backend.app import asr, config

    model = args.models[0]
    fields, rows = read_manifest(args.manifest)
    todo = [r for r in rows if not (r.get("reference_text") or "").strip() and not is_excluded(r)
            and (ROOT / r["audio_path"]).exists()]
    if args.limit:
        todo = todo[:args.limit]
    print(f"Writing {model} drafts for {len(todo)} clips without a reference "
          f"({len(rows) - len(todo)} already have text or are excluded)")
    if not todo:
        return
    config.WHISPER_MODEL, config.WHISPER_COMPUTE_TYPE = model, args.compute_type
    asr.get_model.cache_clear()
    t_all = time.perf_counter()
    for k, r in enumerate(todo, 1):
        t = time.perf_counter()
        r["reference_text"] = asr.transcribe(str(ROOT / r["audio_path"]))["text"]
        r["reference_source"] = f"draft:{Path(model).name}"
        save_manifest(args.manifest, fields, rows)
        print(f"  [{k}/{len(todo)}] {time.perf_counter() - t:5.1f}s  {r['clip_id']}  {r['reference_text'][:60]}",
              flush=True)
    print(f"\nDone in {time.perf_counter() - t_all:.0f}s. Now listen to each clip, fix its reference_text, "
          f"and set reference_source to human. Drafts are not scored until then.")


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
    ap.add_argument("--transcribe-only", action="store_true",
                    help="no WER: transcribe clips (references not needed), report speed, save transcripts")
    ap.add_argument("--write-drafts", action="store_true",
                    help="transcribe clips that have no reference_text and write the result into the manifest "
                         "as a draft (reference_source=draft:MODEL) to correct by ear; uses the first --models")
    ap.add_argument("--include-drafts", action="store_true",
                    help="also score unchecked drafts (biased toward the model that wrote them - debugging only)")
    ap.add_argument("--exclude", nargs="+", metavar="CLIP_ID",
                    help="leave these clips out of drafting and scoring for good (e.g. wrong language, music)")
    ap.add_argument("--reason", default="", help="why, stored with --exclude (e.g. 'not English')")
    ap.add_argument("--restore", nargs="+", metavar="CLIP_ID",
                    help="undo --exclude; the clip comes back as a draft to check by ear")
    args = ap.parse_args(argv)

    if args.exclude or args.restore:
        ids = args.exclude or args.restore
        missing = set_excluded(args.manifest, ids, exclude=bool(args.exclude), reason=args.reason)
        done = [c for c in ids if c not in missing]
        print(f"{'Excluded' if args.exclude else 'Restored'} {len(done)} clip(s): {', '.join(done)}")
        if missing:
            print(f"Not in the manifest: {', '.join(missing)}")
        _, rows = read_manifest(args.manifest)
        print(f"Manifest: {sum(is_excluded(r) for r in rows)} excluded, "
              f"{sum(is_scorable(r) for r in rows)} scorable of {len(rows)}")
        return
    if args.write_drafts:
        write_drafts(args)
        return
    rows, n_no_ref, n_missing = load_rows(args.manifest, need_reference=not args.transcribe_only,
                                          include_drafts=args.include_drafts)
    if args.limit:
        rows = rows[:args.limit]
    if args.transcribe_only:
        print(f"{len(rows)} clips to transcribe (no WER: transcribe-only), {n_missing} with missing audio")
    else:
        print(f"{len(rows)} clips to score; skipped {n_no_ref} without a checked reference "
              f"(empty or draft), {n_missing} with missing audio")
    if not rows:
        sys.exit("Nothing to score: fill reference_text in the manifest first "
                 "(or use --transcribe-only for speed + transcripts).")

    from faster_whisper.audio import decode_audio

    durations = {r["clip_id"]: len(decode_audio(str(ROOT / r["audio_path"]))) / 16_000 for r in rows}
    machine = f"{platform.machine()} {platform.system()} ({platform.processor() or 'cpu'})"
    stamp = f"{datetime.now():%Y%m%d_%H%M}"
    RESULTS.mkdir(parents=True, exist_ok=True)

    if args.transcribe_only:
        for model in args.models:
            print(f"\n== {model} ({args.compute_type}) - transcribe only")
            summary, out = transcribe_only(model, rows, args.compute_type, durations)
            path = RESULTS / f"transcripts_{Path(model).name}_{stamp}.csv"
            with path.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(out[0]))
                w.writeheader()
                w.writerows(out)
            print(f"  RTF {summary['rtf']:.2f} on {summary['n_clips']} clips ({summary['audio_minutes']} min) "
                  f"on {machine}\n  saved {path.relative_to(ROOT)} - NOT a reference: WER needs human transcripts")
        return

    summaries, all_clips = [], []
    for model in args.models:
        print(f"\n== {model} ({args.compute_type})")
        summary, per_clip = run_model(model, rows, args.compute_type, durations)
        print(f"  WER {summary['wer']:.1%}  CER {summary['cer']:.1%}  RTF {summary['rtf']:.2f}  "
              f"by tier {summary['wer_by_tier']}")
        summaries.append(summary)
        all_clips += per_clip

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
