"""Cut 30-60 s speech clips (16 kHz mono 16-bit WAV) from YouTube videos for the ASR eval set.

Each clip starts and ends inside a pause (Silero VAD, as bundled with faster-whisper), so
words are never cut in half. Intros, music and silence are skipped where possible. Every
clip is tagged with the video's licence:
  Tier A = Creative Commons  -> may be used for training later
  Tier B = standard licence  -> evaluation / analysis only, never redistributed

    python scripts/fetch_yt_clips.py --dry-run --from-sources 1           # what would be fetched
    python scripts/fetch_yt_clips.py --from-sources 3 --batch-videos 4     # quick test batch (4 videos)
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
import os
import shutil
import signal
import subprocess
import sys
import time
import wave
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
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
          "duration_sec", "license_tier", "reference_text", "reference_source"]
# reference_source: "" (no transcript yet), "draft:<model>" (machine draft - NOT scored), "human" (checked by ear)
OLD_FIELDS = FIELDS[:-1]
CC_FILTER = "EgIwAQ%3D%3D"   # YouTube's own "Creative Commons" search filter
STATE = CACHE / "fetch_state.json"   # videos with no usable windows left / repeated download failures
MAX_FAILS = 2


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
        if reader.fieldnames not in (FIELDS, OLD_FIELDS):
            sys.exit(f"{path} has columns {reader.fieldnames}, expected {FIELDS}. "
                     "Move the old file aside and re-run.")
        return [{k: r.get(k) or "" for k in FIELDS} for r in reader]


def write_manifest(rows: list[dict], path: Path = MANIFEST) -> None:
    """Rewrite the whole manifest (always with the current columns)."""
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows({k: r.get(k) or "" for k in FIELDS} for r in rows)
    tmp.replace(path)


def append_manifest(rows: list[dict], path: Path = MANIFEST) -> None:
    new_file = not path.exists() or not path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not new_file and path.read_text(encoding="utf-8").splitlines()[0].split(",") == OLD_FIELDS:
        write_manifest(read_manifest(path) + rows, path)   # migrate an old manifest to the new columns
        return
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new_file:
            w.writeheader()
        w.writerows(rows)


def load_state() -> dict:
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    return {"exhausted": set(state.get("exhausted", [])), "failed": dict(state.get("failed", {}))}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"exhausted": sorted(state["exhausted"]), "failed": state["failed"]}, indent=1))


def write_wav(path: Path, audio: np.ndarray) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def video_meta(url: str) -> tuple[dict | None, str]:
    """Metadata without downloading. Returns (meta, "") or (None, reason)."""
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        return None, str(e).splitlines()[0][:140]
    license_ = info.get("license") or "Standard YouTube License"
    return {"video_id": info["id"], "url": f"https://www.youtube.com/watch?v={info['id']}",
            "title": info.get("title") or "", "duration": info.get("duration") or 0,
            "is_live": bool(info.get("is_live")), "license": license_, "tier": license_tier(license_)}, ""


# Low-bitrate Opus (~50-70 kbps) is plenty for 16 kHz ASR and halves the bytes to fetch:
# YouTube throttles many audio streams to roughly real-time speed.
AUDIO_FORMAT = "bestaudio[abr<=72]/bestaudio/best"


def download_wav(meta: dict, max_secs: int, timeout: int) -> tuple[Path | None, str]:
    """First max_secs of audio as 16 kHz mono 16-bit WAV. Returns (path, "") or (None, reason).

    yt-dlp runs as a subprocess in its own process group so a slow (throttled) download
    can be killed cleanly - including the ffmpeg it starts - after `timeout` seconds.
    """
    CACHE.mkdir(parents=True, exist_ok=True)
    vid = meta["video_id"]
    out = CACHE / f"{vid}.wav"
    if out.exists():
        return out, ""
    cmd = [sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "--no-progress", "--no-playlist",
           "-f", AUDIO_FORMAT, "-o", str(CACHE / "%(id)s.raw.%(ext)s"), meta["url"]]
    if meta["duration"] > max_secs:
        cmd[-1:-1] = ["--download-sections", f"*0-{max_secs}"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        for f in CACHE.glob(f"{vid}.raw.*"):
            f.unlink(missing_ok=True)
        return None, f"download slower than {timeout}s (throttled) - skipped"
    raws = sorted(f for f in CACHE.glob(f"{vid}.raw.*") if not f.name.endswith(".part"))
    if proc.returncode != 0 or not raws:
        msg = (err or "no file produced").strip().splitlines()
        return None, f"download failed: {msg[-1][:140] if msg else proc.returncode}"
    conv = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(raws[0]),
                           "-t", str(max_secs), "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(out)],
                          capture_output=True, text=True)
    for r in CACHE.glob(f"{vid}.raw.*"):
        r.unlink(missing_ok=True)
    if conv.returncode != 0:
        out.unlink(missing_ok=True)
        return None, f"ffmpeg failed: {conv.stderr.strip()[:140]}"
    return out, ""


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
    ap.add_argument("--max-minutes", type=float, default=6, help="only download the first N minutes (default: 6)")
    ap.add_argument("--workers", type=int, default=4, help="videos downloaded in parallel (default: 4)")
    ap.add_argument("--download-timeout", type=int, default=240,
                    help="skip a video whose download takes longer than this many seconds (default: 240)")
    ap.add_argument("--batch-videos", type=int, metavar="N",
                    help="try at most N new videos this run - for quick test batches")
    ap.add_argument("--min-sec", type=float, default=30, help="shortest clip in seconds (default: 30)")
    ap.add_argument("--max-sec", type=float, default=60, help="longest clip in seconds (default: 60)")
    ap.add_argument("--skip-intro", type=float, default=20, help="ignore the first N seconds (default: 20)")
    ap.add_argument("--min-speech-ratio", type=float, default=0.7, help="drop clips with less speech (default: 0.7)")
    ap.add_argument("--retry-failed", action="store_true",
                    help=f"retry videos whose download already failed {MAX_FAILS} times")
    ap.add_argument("--keep-cache", action="store_true", help="keep the full downloaded WAV in eval/data/.cache")
    ap.add_argument("--dry-run", action="store_true", help="list videos, licences and planned clips; no downloads")
    args = ap.parse_args(argv)
    if not (args.urls or args.from_sources or args.cc_search):
        ap.error("give video URLs, --from-sources N or --cc-search QUERY")
    if not args.min_sec < args.max_sec:
        ap.error("--min-sec must be below --max-sec")
    return args


def video_id_of(url: str) -> str:
    return url.split("v=")[-1].split("&")[0]


def prepare(url: str, category: str, args: argparse.Namespace, room: int) -> dict:
    """Worker: metadata + licence filter + download. Returns a result dict (never raises)."""
    t0 = time.perf_counter()
    res = {"url": url, "category": category, "meta": None, "wav": None, "status": "fail", "reason": ""}
    try:
        meta, err = video_meta(url)
        res["meta"] = meta
        if not meta:
            res["reason"] = err
        elif args.tier != "any" and meta["tier"] != args.tier:
            res.update(status="skip", reason=f"tier {meta['tier']} ({meta['license']})")
        elif meta["is_live"] or meta["duration"] < args.min_sec + args.skip_intro:
            res.update(status="skip", reason="live or too short")
        elif args.dry_run:
            span = min(meta["duration"], args.max_minutes * 60) - args.skip_intro
            res.update(status="ok", planned=min(room, int(span // args.max_sec) or 1))
        else:
            wav, err = download_wav(meta, int(args.max_minutes * 60), args.download_timeout)
            res.update(wav=wav, status="ok" if wav else "fail", reason=err)
    except Exception as e:   # keep the batch going; the summary lists every failure
        res["reason"] = f"{type(e).__name__}: {e}"[:160]
    res["secs"] = time.perf_counter() - t0
    return res


def cut_clips(res: dict, args: argparse.Namespace, have_ids: set[str], want: int) -> list[dict]:
    """VAD + slicing for one downloaded video; writes WAVs and returns manifest rows."""
    from faster_whisper.audio import decode_audio

    meta, wav = res["meta"], res["wav"]
    vid = meta["video_id"]
    audio = decode_audio(str(wav), sampling_rate=SR)
    plans = plan_clips(speech_segments(audio), min_sec=args.min_sec, max_sec=args.max_sec,
                       target_sec=(args.min_sec + args.max_sec) / 2, skip_intro=args.skip_intro,
                       min_speech_ratio=args.min_speech_ratio)
    plans = [c for c in plans if rms_dbfs(audio[int(c.start * SR):int(c.end * SR)]) > -40]
    plans = [c for c in plans if f"{vid}_{int(c.start * 1000):07d}" not in have_ids]
    chosen = spread(plans, want)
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
                     "duration_sec": f"{c.duration:.2f}", "license_tier": meta["tier"], "reference_text": "",
                     "reference_source": ""})
    res["windows"] = len(plans)
    if not args.keep_cache:
        wav.unlink(missing_ok=True)
    return rows


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if not args.dry_run:
        for tool in ("ffmpeg", "deno"):
            if not shutil.which(tool):
                sys.exit(f"{tool} not found - install it first: brew install {tool}")

    existing = read_manifest()
    have_ids = {r["clip_id"] for r in existing}
    per_video: dict[str, int] = {}
    for r in existing:
        per_video[r["video_id"]] = per_video.get(r["video_id"], 0) + 1
    total = len(existing)
    if total >= args.target_clips:
        print(f"Manifest already has {total} clips (target {args.target_clips}). Raise --target-clips for more.")
        return

    state = load_state()

    def wanted(url: str) -> bool:
        vid = video_id_of(url)
        if per_video.get(vid, 0) >= args.per_video or vid in state["exhausted"]:
            return False
        return args.retry_failed or state["failed"].get(vid, 0) < MAX_FAILS

    jobs = [(u, c) for u, c in candidates(args) if wanted(u)]
    print(f"{len(jobs)} candidate videos still needing clips; manifest has {total}, target {args.target_clips}; "
          f"{args.workers} parallel downloads, {args.max_minutes:g} min each, timeout {args.download_timeout}s"
          f"{' (dry run)' if args.dry_run else ''}\n", flush=True)
    CLIPS.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()
    queue, pending, attempted, results = iter(jobs), {}, 0, []

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        def feed() -> None:
            nonlocal attempted
            while (len(pending) < args.workers
                   and total + len(pending) * args.per_video < args.target_clips
                   and (args.batch_videos is None or attempted < args.batch_videos)):
                job = next(queue, None)
                if job is None:
                    return
                room = args.per_video - per_video.get(video_id_of(job[0]), 0)
                pending[pool.submit(prepare, job[0], job[1], args, room)] = room
                attempted += 1

        feed()
        while pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for fut in done:
                room = pending.pop(fut)
                res = fut.result()
                results.append(res)
                meta = res["meta"] or {}
                tag = (f"{meta.get('video_id', video_id_of(res['url']))} [tier {meta.get('tier', '?')}, "
                       f"{meta.get('duration', 0) // 60} min] {meta.get('title', '')[:50]}")
                if res["status"] == "ok" and args.dry_run:
                    n = min(res["planned"], args.target_clips - total)
                    total += n
                    print(f"→ {tag}: would cut up to {n} clip(s) - licence {meta['license']}", flush=True)
                elif res["status"] == "ok" and total < args.target_clips:
                    try:
                        rows = cut_clips(res, args, have_ids, min(room, args.target_clips - total))
                    except Exception as e:
                        res.update(status="fail", reason=f"cutting failed: {type(e).__name__}: {e}"[:160])
                        print(f"✗ {tag}: {res['reason']}", flush=True)
                        continue
                    append_manifest(rows)
                    have_ids.update(r["clip_id"] for r in rows)
                    total += len(rows)
                    per_video[meta["video_id"]] = per_video.get(meta["video_id"], 0) + len(rows)
                    res["clips"] = len(rows)
                    if res["windows"] < room:   # this video has no more usable windows
                        state["exhausted"].add(meta["video_id"])
                    state["failed"].pop(meta["video_id"], None)
                    print(f"✓ {tag}: {len(rows)} clip(s) of {res['windows']} usable windows in "
                          f"{res['secs']:.0f}s - total {total}/{args.target_clips}", flush=True)
                elif res["status"] == "ok":
                    if res["wav"] and not args.keep_cache:
                        res["wav"].unlink(missing_ok=True)
                else:
                    vid = video_id_of(res["url"])
                    if res["status"] == "skip":
                        if res["reason"] == "live or too short":   # tier skips depend on --tier, so not stored
                            state["exhausted"].add(vid)
                    else:
                        state["failed"][vid] = state["failed"].get(vid, 0) + 1
                    mark = "-" if res["status"] == "skip" else "✗"
                    print(f"{mark} {tag}: {res['reason']} ({res['secs']:.0f}s)", flush=True)
            if not args.dry_run:
                save_state(state)
            feed()

    fails = [r for r in results if r["status"] == "fail"]
    ok = [r for r in results if r.get("clips")]
    print(f"\nDone in {time.perf_counter() - t_start:.0f}s: {len(results)} videos tried, "
          f"{len(ok)} gave clips, {sum(r['status'] == 'skip' for r in results)} skipped, {len(fails)} failed.")
    for r in fails:
        print(f"  ✗ {r['url']}: {r['reason']}")
    verb = "would have" if args.dry_run else "now has"
    print(f"Manifest {verb} {total} clips. Next: fill reference_text in {MANIFEST.relative_to(ROOT)} by ear.")


if __name__ == "__main__":
    main()
