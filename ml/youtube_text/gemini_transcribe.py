"""Alternative step 1: Gemini watches the YouTube video and writes a VERBATIM transcript
with speaker roles (learner / tutor). Better than auto-captions for knowing who said
what, so it's the better choice for a small, high-quality sample set.

    GEMINI_API_KEY=... in the repo .env             # from Google AI Studio
    python ml/youtube_text/gemini_transcribe.py https://www.youtube.com/watch?v=XXXX ...
    python ml/youtube_text/gemini_transcribe.py --from-sources 2     # 2 videos per line of sources.txt
    python ml/youtube_text/gemini_transcribe.py --max-minutes 10 URL # only the first 10 minutes

Output: data/gemini/<video_id>.json, and a row in data/videos.jsonl (with license tier).
Then: python ml/youtube_text/label_utterances.py --source gemini

Notes
- Only PUBLIC videos work. Long videos are processed in 10-minute pieces.
- Low media resolution + 1 frame every 10 s: we only need the audio, so this cuts cost a lot.
- Spot-check output against the video: Gemini can still "tidy up" grammar despite the prompt.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Literal

import yt_dlp
from fetch_subs import list_videos, read_sources
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from backend.app import config  # noqa: E402,F401  (loads GEMINI_API_KEY / GEMINI_MODEL from .env)
from backend.app.llm import GEMINI_MODEL, gemini_generate  # noqa: E402

DATA = HERE / "data"
OUT = DATA / "gemini"
VIDEOS = DATA / "videos.jsonl"
MODEL = GEMINI_MODEL  # same model as the app; set GEMINI_MODEL in .env
PIECE_SECS = 600

PROMPT = """This video is a spoken-English practice session or mock interview. A learner \
(usually an Indian whose first language is Hindi) talks with a tutor, interviewer or examiner.

Transcribe the speech from {start} to {end} VERBATIM. This is for a dataset of learner \
mistakes, so accuracy to what was actually said matters more than readability:
- NEVER correct grammar, tense, articles or word choice. "yesterday I go to office" stays exactly so.
- Keep fillers (um, uh, hmm, matlab, basically, actually), repetitions and false starts ("I- I went").
- Write Hindi or Hinglish words in Roman script as spoken (e.g. "mujhe nahi pata"), not Devanagari.
- Write [inaudible] for unclear words; do not guess.
- Ignore background music and on-screen text that is not spoken.

Split into turns. For each turn give:
- start: mm:ss of the ORIGINAL video
- speaker: the role - "learner" (a person practising English or being interviewed), \
"tutor" (tutor, interviewer, examiner, host) or "other"
- speaker_id: a stable id per distinct PERSON, numbered by first appearance: learner_1, \
learner_2, tutor_1, ... Group interviews have several learners - give each their own id \
and keep it for all their turns. Never use real names as ids.
{known}
If the recording starts or ends mid-sentence, begin or end that turn with "…"."""


class Turn(BaseModel):
    start: str
    speaker: Literal["learner", "tutor", "other"]
    speaker_id: str = Field(description="learner_1, learner_2, tutor_1, ... stable per person")
    text: str


class Transcript(BaseModel):
    turns: list[Turn]


def video_meta(url: str, category: str) -> dict | None:
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        print(f"  ! {url}: {e}")
        return None
    license_ = info.get("license") or "Standard YouTube License"
    return {
        "video_id": info["id"], "url": f"https://www.youtube.com/watch?v={info['id']}",
        "category": category, "title": info.get("title"), "channel": info.get("channel"),
        "duration": info.get("duration") or 0, "upload_date": info.get("upload_date"),
        "license": license_, "tier": "A" if "creative commons" in license_.lower() else "B",
        "manual_sub_langs": [], "sub_files": [],
    }


def mmss(secs: int) -> str:
    return f"{secs // 60:02d}:{secs % 60:02d}"


def _known(turns: list[dict]) -> str:
    """Tell Gemini who already spoke in earlier 10-min pieces, so ids stay consistent."""
    if not turns:
        return ""
    last = {}
    for t in turns:
        last[t["speaker_id"]] = t["text"][:80]
    lines = "\n".join(f'  {sid}: last said "{txt}"' for sid, txt in last.items())
    return f"Speakers already identified earlier in this video (reuse these ids for the same people):\n{lines}"


def transcribe(client: genai.Client, url: str, duration: int, max_secs: int | None) -> list[dict]:
    end_all = min(duration, max_secs) if max_secs else duration
    turns: list[dict] = []
    for start in range(0, max(end_all, 1), PIECE_SECS):
        end = min(start + PIECE_SECS, end_all)
        print(f"    {mmss(start)}-{mmss(end)} ...", flush=True)
        resp = gemini_generate(
            client, model=MODEL, waits=(15, 45, 90, 180),
            contents=types.Content(parts=[
                types.Part(
                    file_data=types.FileData(file_uri=url),
                    video_metadata=types.VideoMetadata(start_offset=f"{start}s", end_offset=f"{end}s", fps=0.1),
                ),
                types.Part(text=PROMPT.format(start=mmss(start), end=mmss(end), known=_known(turns))),
            ]),
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Transcript,
                media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
                temperature=0.0,
            ),
        )
        if resp.parsed is None:
            print(f"    ! no parseable transcript for {mmss(start)}-{mmss(end)}, skipped")
            continue
        turns += [t.model_dump() for t in resp.parsed.turns]
    return turns


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--category", default="free_talk", help="category for URLs given directly")
    ap.add_argument("--from-sources", type=int, metavar="N", help="take N videos per line of sources.txt")
    ap.add_argument("--max-minutes", type=int, help="only transcribe the first N minutes of each video")
    args = ap.parse_args()

    if not os.getenv("GEMINI_API_KEY") and not os.getenv("GOOGLE_API_KEY"):
        sys.exit("Set GEMINI_API_KEY (get one at Google AI Studio).")
    jobs = [(u, args.category) for u in args.urls]
    if args.from_sources:
        for category, src, _ in read_sources(HERE / "sources.txt"):
            jobs += [(f"https://www.youtube.com/watch?v={v}", category)
                     for v in list_videos(src, args.from_sources)]
    if not jobs:
        sys.exit("Give video URLs or --from-sources N")

    OUT.mkdir(parents=True, exist_ok=True)
    known = {(row := json.loads(line))["video_id"]: row for line in VIDEOS.open()} if VIDEOS.exists() else {}
    client = genai.Client()

    for url, category in jobs:
        meta = video_meta(url, category)
        if not meta:
            continue
        vid = meta["video_id"]
        if (OUT / f"{vid}.json").exists():
            print(f"= {vid} already transcribed")
            continue
        print(f"→ {vid} [{category}, tier {meta['tier']}, {meta['duration'] // 60} min] {meta['title'][:60]}")
        max_secs = args.max_minutes * 60 if args.max_minutes else None
        try:
            turns = transcribe(client, meta["url"], meta["duration"], max_secs)
        except errors.ClientError as e:   # bad key, private video, quota, unsupported model
            print(f"  ! {vid}: {e}")
            continue
        except errors.ServerError as e:
            print(f"  ! {vid}: Gemini server error, try again later ({e})")
            time.sleep(5)
            continue
        (OUT / f"{vid}.json").write_text(json.dumps({**meta, "transcriber": MODEL, "turns": turns},
                                                    ensure_ascii=False, indent=1))
        if vid not in known:
            with VIDEOS.open("a") as f:
                f.write(json.dumps(meta, ensure_ascii=False) + "\n")
            known[vid] = meta
        n_learner = sum(t["speaker"] == "learner" for t in turns)
        learners = sorted({t["speaker_id"] for t in turns if t["speaker"] == "learner"})
        print(f"  ✓ {len(turns)} turns ({n_learner} learner turns from "
              f"{len(learners)} learner(s): {', '.join(learners)})")


if __name__ == "__main__":
    main()
