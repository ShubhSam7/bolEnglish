"""Cut 30-60 s speech clips (16 kHz mono 16-bit WAV) from YouTube videos for the ASR eval set.

Each clip starts and ends inside a pause (Silero VAD, as bundled with faster-whisper), so
words are never cut in half. Intros, music and silence are skipped where possible. Every
clip is tagged with the video's licence:
  Tier A = Creative Commons  -> may be used for training later
  Tier B = standard licence  -> evaluation / analysis only, never redistributed

    python scripts/fetch_yt_clips.py --dry-run --from-sources 1           # what would be fetched
    python scripts/fetch_yt_clips.py --from-sources 2 --target-clips 75    # 2 videos per sources.txt line
    python scripts/fetch_yt_clips.py --cc-search "mock interview India" --tier A
    python scripts/fetch_yt_clips.py URL1 URL2 --category job_interview

Writes eval/data/clips/<video_id>_<start_ms>.wav (gitignored) and appends rows to
eval/data/manifest.csv with an EMPTY reference_text: listen to each clip and type exactly
what was said (mistakes, fillers and Hindi words included) before running compute_wer.py.
Re-running is safe: clips already in the manifest are skipped, and --target-clips counts
the clips already there.

Needs ffmpeg and deno (brew install ffmpeg deno) plus yt-dlp-ejs (in requirements.txt).
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml" / "youtube_text"))
from fetch_subs import list_videos, read_sources  # noqa: E402

SR = 16_000
CLIPS = ROOT / "eval" / "data" / "clips"
CACHE = ROOT / "eval" / "data" / ".cache"
MANIFEST = ROOT / "eval" / "data" / "manifest.csv"
GEMINI = ROOT / "ml" / "youtube_text" / "data" / "gemini"
SOURCES = ROOT / "ml" / "youtube_text" / "sources.txt"
FIELDS = ["clip_id", "audio_path", "source_url", "video_id", "speaker_id",
          "duration_sec", "license_tier", "reference_text"]
CC_FILTER = "EgIwAQ%3D%3D"   # YouTube's own "Creative Commons" search filter


# ---------- pure helpers (unit-tested) ----------
@dataclass(frozen=True)
class Clip:
    start: float
    end: float
    speech_ratio: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def license_tier(license_: str | None) -> str:
    """Same rule as ml/youtube_text/fetch_subs.py: Creative Commons -> A, anything else -> B."""
    return "A" if license_ and "creative commons" in license_.lower() else "B"


def plan_clips(speech: list[tuple[float, float]], *, min_sec: float = 30, max_sec: float = 60,
               target_sec: float = 45, min_gap: float = 0.5, max_pad: float = 0.3,
               skip_intro: float = 20, min_speech_ratio: float = 0.7) -> list[Clip]:
    """Group VAD speech segments (seconds) into clips of min_sec..max_sec.

    A clip may only end where the pause after a segment is at least `min_gap` seconds
    (or at the last segment), and the cut sits inside that pause, so no word is cut.
    It ends at the first such pause past `target_sec`, otherwise at the last one before
    `max_sec`. Clips that are mostly non-speech (music, silence) are dropped.
    """
    segs = sorted(speech)
    clips: list[Clip] = []
    # start at the first segment that BEGINS after the intro (never mid-word)
    i = next((k for k, (s, _) in enumerate(segs) if s >= skip_intro), len(segs))
    while i < len(segs):
        gap_before = segs[i][0] - segs[i - 1][1] if i else max_pad
        start = segs[i][0] - min(gap_before / 2, max_pad)
        best_cut: int | None = None
        j = i
        while j < len(segs):
            gap_after = segs[j + 1][0] - segs[j][1] if j + 1 < len(segs) else max_pad * 2
            end = segs[j][1] + min(gap_after / 2, max_pad)
            if end - start > max_sec:
                break
            if gap_after >= min_gap and end - start >= min_sec:
                best_cut = j
                if end - start >= target_sec:
                    break
            j += 1
        if best_cut is None:          # no clean cut in range: restart after the next pause
            i += 1
            continue
        gap_after = segs[best_cut + 1][0] - segs[best_cut][1] if best_cut + 1 < len(segs) else max_pad * 2
        end = segs[best_cut][1] + min(gap_after / 2, max_pad)
        speech_s = sum(e - s for s, e in segs[i:best_cut + 1])
        if speech_s / (end - start) >= min_speech_ratio:
            clips.append(Clip(round(start, 2), round(end, 2), round(speech_s / (end - start), 3)))
        i = best_cut + 1
    return clips


def spread(items: list, k: int) -> list:
    """Pick up to k items evenly spread over the list (different parts of a video -> more speakers)."""
    if len(items) <= k:
        return items
    return [items[round(x)] for x in np.linspace(0, len(items) - 1, k)]


def mmss_to_sec(t: str) -> float:
    parts = [float(p) for p in t.strip().split(":")]
    return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))


def dominant_speaker(turns: list[dict], start: float, end: float) -> str | None:
    """speaker_id with the most words starting inside [start, end), from a Gemini transcript."""
    words: dict[str, int] = {}
    for t in turns:
        try:
            ts = mmss_to_sec(t["start"])
        except (KeyError, ValueError):
            continue
        if start <= ts < end:
            sid = t.get("speaker_id") or t.get("speaker") or "unknown"
            words[sid] = words.get(sid, 0) + len(t.get("text", "").split())
    return max(words, key=words.get) if words else None


# ---------- I/O ----------
def read_manifest(path: Path = MANIFEST) -> list[dict]:
    if not path.exists() or not path.read_text().strip():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            sys.exit(f"{path} has columns {reader.fieldnames}, expected {FIELDS}. "
                     "Move the old file aside and re-run.")
        return list(reader)


def append_manifest(rows: list[dict], path: Path = MANIFEST) -> None:
    new_file = not path.exists() or not path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        w.writerows(rows)


def write_wav(path: Path, audio: np.ndarray) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def video_meta(url: str) -> dict | None:
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        print(f"  ! {url}: {str(e).splitlines()[0][:120]}")
        return None
    license_ = info.get("license") or "Standard YouTube License"
    return {"video_id": info["id"], "url": f"https://www.youtube.com/watch?v={info['id']}",
            "title": info.get("title") or "", "duration": info.get("duration") or 0,
            "is_live": bool(info.get("is_live")), "license": license_, "tier": license_tier(license_)}


def download_wav(meta: dict, max_secs: int) -> Path | None:
    """Download only the first max_secs of audio and convert to 16 kHz mono 16-bit WAV."""
    import yt_dlp
    from yt_dlp.utils import download_range_func

    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / f"{meta['video_id']}.wav"
    if out.exists():
        return out
    opts = {"quiet": True, "no_warnings": True, "format": "bestaudio/best",
            "outtmpl": str(CACHE / "%(id)s.raw.%(ext)s")}
    if meta["duration"] > max_secs:
        opts["download_ranges"] = download_range_func(None, [(0, max_secs)])
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([meta["url"]])
    except yt_dlp.utils.DownloadError as e:
        print(f"  ! download failed: {str(e).splitlines()[0][:160]}")
        return None
    raws = sorted(CACHE.glob(f"{meta['video_id']}.raw.*"))
    if not raws:
        print("  ! download produced no file")
        return None
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(raws[0]),
           "-t", str(max_secs), "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(out)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    for r in raws:
        r.unlink(missing_ok=True)
    if result.returncode != 0:
        print(f"  ! ffmpeg failed: {result.stderr.strip()[:160]}")
        out.unlink(missing_ok=True)
        return None
    return out


def speech_segments(audio: np.ndarray) -> list[tuple[float, float]]:
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    opts = VadOptions(threshold=0.5, min_speech_duration_ms=250, min_silence_duration_ms=300, speech_pad_ms=100)
    return [(t["start"] / SR, t["end"] / SR) for t in get_speech_timestamps(audio, opts)]


def rms_dbfs(audio: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0
    return 20 * np.log10(max(rms, 1e-9))


# ---------- CLI ----------
def candidates(args: argparse.Namespace) -> list[tuple[str, str]]:
    jobs = [(u, args.category) for u in args.urls]
    for q in args.cc_search or []:
        url = f"https://www.youtube.com/results?search_query={quote_plus(q)}&sp={CC_FILTER}"
        jobs += [(f"https://www.youtube.com/watch?v={v}", args.category) for v in list_videos(url, args.search_n)]
    if args.from_sources:
        for category, src, _ in read_sources(args.sources):
            jobs += [(f"https://www.youtube.com/watch?v={v}", category) for v in list_videos(src, args.from_sources)]
    seen, unique = set(), []
    for url, cat in jobs:
        if url not in seen:
            seen.add(url)
            unique.append((url, cat))
    return unique


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="\n\n".join(__doc__.split("\n\n")[1:]))
    ap.add_argument("urls", nargs="*", help="YouTube video URLs")
    ap.add_argument("--from-sources", type=int, metavar="N", help="take N videos per line of sources.txt")
    ap.add_argument("--sources", type=Path, default=SOURCES, help="sources file (default: ml/youtube_text/sources.txt)")
    ap.add_argument("--cc-search", action="append", metavar="QUERY",
                    help="YouTube search restricted to Creative Commons videos (repeatable)")
    ap.add_argument("--search-n", type=int, default=15, help="videos per --cc-search query (default: 15)")
    ap.add_argument("--category", default="free_talk", help="category for URLs / CC searches")
    ap.add_argument("--tier", choices=["A", "B", "any"], default="any",
                    help="keep only Tier A (Creative Commons), only Tier B, or both (default)")
    ap.add_argument("--target-clips", type=int, default=50,
                    help="stop when the manifest holds this many clips (default: 50)")
    ap.add_argument("--per-video", type=int, default=3, help="max clips per video, for speaker variety (default: 3)")
    ap.add_argument("--max-minutes", type=float, default=10, help="only download the first N minutes (default: 10)")
    ap.add_argument("--min-sec", type=float, default=30, help="shortest clip in seconds (default: 30)")
    ap.add_argument("--max-sec", type=float, default=60, help="longest clip in seconds (default: 60)")
    ap.add_argument("--skip-intro", type=float, default=20, help="ignore the first N seconds (default: 20)")
    ap.add_argument("--min-speech-ratio", type=float, default=0.7, help="drop clips with less speech (default: 0.7)")
    ap.add_argument("--keep-cache", action="store_true", help="keep the full downloaded WAV in eval/data/.cache")
    ap.add_argument("--dry-run", action="store_true", help="list videos, licences and planned clips; no downloads")
    args = ap.parse_args(argv)
    if not (args.urls or args.from_sources or args.cc_search):
        ap.error("give video URLs, --from-sources N or --cc-search QUERY")
    if not args.min_sec < args.max_sec:
        ap.error("--min-sec must be below --max-sec")
    return args


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if not args.dry_run:
        for tool in ("ffmpeg", "deno"):
            if not shutil.which(tool):
                sys.exit(f"{tool} not found - install it first: brew install {tool}")

    existing = read_manifest()
    have_ids = {r["clip_id"] for r in existing}
    per_video_have: dict[str, int] = {}
    for r in existing:
        per_video_have[r["video_id"]] = per_video_have.get(r["video_id"], 0) + 1
    total = len(existing)
    if total >= args.target_clips:
        print(f"Manifest already has {total} clips (target {args.target_clips}). Raise --target-clips for more.")
        return

    jobs = candidates(args)
    print(f"{len(jobs)} candidate videos; manifest has {total} clips, target {args.target_clips}"
          f"{' (dry run)' if args.dry_run else ''}\n")
    CLIPS.mkdir(parents=True, exist_ok=True)
    max_secs = int(args.max_minutes * 60)
    usable = args.min_sec + args.skip_intro

    for url, category in jobs:
        if total >= args.target_clips:
            break
        meta = video_meta(url)
        if not meta:
            continue
        vid = meta["video_id"]
        tag = f"{vid} [tier {meta['tier']}, {meta['duration'] // 60} min, {category}] {meta['title'][:55]}"
        if args.tier != "any" and meta["tier"] != args.tier:
            print(f"- skip {tag}: tier {meta['tier']} ({meta['license']})")
            continue
        if meta["is_live"] or meta["duration"] < usable:
            print(f"- skip {tag}: live or shorter than {usable:.0f}s")
            continue
        room = args.per_video - per_video_have.get(vid, 0)
        if room <= 0:
            print(f"= {tag}: already has {args.per_video} clips")
            continue
        if args.dry_run:
            span = min(meta["duration"], max_secs) - args.skip_intro
            n = min(room, int(span // args.max_sec) or 1, args.target_clips - total)
            print(f"→ {tag}\n    licence: {meta['license']}; would download {min(meta['duration'], max_secs) // 60:.0f}"
                  f" min and cut up to {n} clip(s)")
            total += n
            continue

        print(f"→ {tag}")
        wav = download_wav(meta, max_secs)
        if not wav:
            continue
        from faster_whisper.audio import decode_audio

        audio = decode_audio(str(wav), sampling_rate=SR)
        plans = plan_clips(speech_segments(audio), min_sec=args.min_sec, max_sec=args.max_sec,
                           target_sec=(args.min_sec + args.max_sec) / 2, skip_intro=args.skip_intro,
                           min_speech_ratio=args.min_speech_ratio)
        plans = [c for c in plans if rms_dbfs(audio[int(c.start * SR):int(c.end * SR)]) > -40]
        plans = [c for c in plans if f"{vid}_{int(c.start * 1000):07d}" not in have_ids]
        chosen = spread(plans, min(room, args.target_clips - total))
        gem = GEMINI / f"{vid}.json"
        turns = json.loads(gem.read_text(encoding="utf-8")).get("turns", []) if gem.exists() else []

        rows = []
        for c in chosen:
            clip_id = f"{vid}_{int(c.start * 1000):07d}"
            path = CLIPS / f"{clip_id}.wav"
            write_wav(path, audio[int(c.start * SR):int(c.end * SR)])
            rows.append({"clip_id": clip_id, "audio_path": path.relative_to(ROOT).as_posix(),
                         "source_url": f"{meta['url']}&t={int(c.start)}s", "video_id": vid,
                         "speaker_id": f"{vid}:{dominant_speaker(turns, c.start, c.end) or 'unknown'}",
                         "duration_sec": f"{c.duration:.2f}", "license_tier": meta["tier"], "reference_text": ""})
        append_manifest(rows)
        total += len(rows)
        per_video_have[vid] = per_video_have.get(vid, 0) + len(rows)
        print(f"  ✓ {len(rows)} clip(s) from {len(plans)} usable windows "
              f"({', '.join(f'{c.duration:.0f}s' for c in chosen)}) - total {total}")
        if not args.keep_cache:
            wav.unlink(missing_ok=True)

    verb = "would have" if args.dry_run else "now has"
    print(f"\nManifest {verb} ~{total} clips. Next: fill reference_text in {MANIFEST.relative_to(ROOT)} by ear.")


if __name__ == "__main__":
    main()
