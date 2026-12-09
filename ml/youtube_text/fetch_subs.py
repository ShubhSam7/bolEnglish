"""Step 1: download caption files (no audio) + metadata for every video in sources.txt.

    python ml/youtube_text/fetch_subs.py                 # all sources
    python ml/youtube_text/fetch_subs.py --limit 3       # quick test: 3 videos per source

Output: ml/youtube_text/data/raw/<video_id>.<lang>.vtt and data/videos.jsonl (one line per video).

Tiering (enforced again in later steps):
  A = uploader chose a Creative Commons license -> may be used for training & released models
  B = standard YouTube license -> PRIVATE use only (eval, error analysis). Never commit/upload.

Run this on your own machine (YouTube blocks most cloud servers). Be polite: it sleeps
between requests. Re-running skips videos already fetched.
"""
import argparse
import json
from pathlib import Path

import yt_dlp

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
VIDEOS = HERE / "data" / "videos.jsonl"
MIN_SECS, MAX_SECS = 120, 60 * 60  # skip shorts and very long streams


def read_sources(path: Path):
    for line in path.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            category, src, n = (p.strip() for p in line.split("|"))
            yield category, src, int(n)


def list_videos(src: str, n: int) -> list[str]:
    opts = {"extract_flat": True, "playlistend": n, "quiet": True, "sleep_interval_requests": 1}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(src, download=False)
    except yt_dlp.utils.DownloadError as e:
        print(f"  ! skipping source {src}: {e}")
        return []
    entries = info.get("entries") or [info]
    return [e["id"] for e in entries if e and e.get("id")][:n]


def fetch_video(video_id: str, category: str) -> dict | None:
    url = f"https://www.youtube.com/watch?v={video_id}"
    opts = {
        "skip_download": True,
        "writesubtitles": True,          # human-made captions (best, rare)
        "writeautomaticsub": True,       # YouTube's auto captions (fallback)
        "subtitleslangs": ["en", "en-orig", "en-IN", "hi"],
        "subtitlesformat": "vtt",
        "outtmpl": str(RAW / "%(id)s.%(ext)s"),
        "quiet": True,
        "sleep_interval_requests": 1,
        "sleep_interval": 2, "max_sleep_interval": 5,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            dur = info.get("duration") or 0
            if not MIN_SECS <= dur <= MAX_SECS:
                return None
            ydl.process_info(info)  # writes the .vtt files
    except yt_dlp.utils.DownloadError as e:
        print(f"  ! {video_id}: {e}")
        return None

    license_ = info.get("license") or "Standard YouTube License"
    manual = sorted(set(info.get("subtitles") or {}) & set(opts["subtitleslangs"]))
    subs = sorted(p.name for p in RAW.glob(f"{video_id}.*.vtt"))
    return {
        "video_id": video_id, "url": url, "category": category,
        "title": info.get("title"), "channel": info.get("channel"),
        "duration": dur, "upload_date": info.get("upload_date"),
        "license": license_, "tier": "A" if "creative commons" in license_.lower() else "B",
        "manual_sub_langs": manual, "sub_files": subs,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=HERE / "sources.txt", type=Path)
    ap.add_argument("--limit", type=int, help="max videos per source (overrides sources.txt)")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)

    done = set()
    if VIDEOS.exists():
        done = {json.loads(line)["video_id"] for line in VIDEOS.open()}

    with VIDEOS.open("a") as out:
        for category, src, n in read_sources(args.sources):
            n = min(n, args.limit) if args.limit else n
            print(f"[{category}] {src}")
            for vid in list_videos(src, n):
                if vid in done:
                    continue
                row = fetch_video(vid, category)
                done.add(vid)
                if row and row["sub_files"]:
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                    out.flush()
                    print(f"  ✓ {vid} tier {row['tier']} {row['sub_files']}  {row['title'][:60]}")
                elif row:
                    print(f"  - {vid}: no captions")
    print(f"\nDone. Metadata in {VIDEOS.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
