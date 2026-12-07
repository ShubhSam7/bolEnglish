"""Step 2: turn caption text into a labelled learner-English dataset with Claude.

For each ~350-word window of a video's captions, Claude:
  - keeps only the LEARNER's speech (drops tutor / interviewer turns),
  - splits it into utterances,
  - marks real grammar mistakes, gives a corrected version + error types,
  - flags text that is probably a caption mis-hearing rather than a learner mistake.

    python ml/youtube_text/label_with_claude.py --dry-run          # count windows + cost estimate, no API calls
    python ml/youtube_text/label_with_claude.py --max-videos 5      # small paid test run
    python ml/youtube_text/label_with_claude.py                     # everything (resumable)
    python ml/youtube_text/label_with_claude.py --source gemini     # use Gemini transcripts instead

Output (one JSON object per learner utterance):
  data/tierA_learner_utterances.jsonl          Creative Commons sources: OK for training
  data/PRIVATE_tierB_learner_utterances.jsonl  standard license: private eval / analysis only
"""
import argparse
import json
import os
import sys
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

from vtt_clean import chunk, parse_vtt

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
MODEL = os.getenv("LABEL_MODEL", "claude-opus-5-5")
PRICES = {  # USD per 1M tokens (input, output), for the --dry-run estimate only
    "claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
}

SYSTEM = """You are building a dataset of real spoken English from Indian learners whose \
first language is usually Hindi. You get YouTube auto-captions (no speaker labels, \
little punctuation, possible mis-hearings) of a {category} recording: a tutor, \
interviewer or examiner talking with a learner.

Do this:
1. Work out who is the LEARNER (hesitant, makes mistakes, answers questions) and who \
is the tutor/interviewer (asks questions, corrects, usually fluent). Return ONLY the \
learner's speech. Skip anything you cannot attribute with reasonable confidence.
2. Split the learner's speech into utterances of one to three sentences. Copy the \
words VERBATIM from the captions: keep fillers, repetitions, Hindi words and \
mistakes. Only add basic punctuation.
3. For each utterance give the minimal grammatical correction (change as little as \
possible) and list each mistake.
4. Captions can mis-hear words. If something looks like a caption error rather than \
a learner error (nonsense words, a homophone that makes no sense), set \
caption_noise_suspected=true and do NOT list it as a learner mistake.
5. If the window has no learner speech (intro, music, tutor monologue), return an \
empty list."""

GEMINI_NOTE = """

This transcript was made by a speech model and already has speaker roles \
(LEARNER / TUTOR). Trust them unless clearly swapped. Treat obvious mis-transcriptions \
the same way as caption errors (caption_noise_suspected)."""


class Mistake(BaseModel):
    original: str
    corrected: str
    type: Literal["tense", "article", "preposition", "subject_verb_agreement",
                  "word_order", "word_choice", "plural", "pronoun", "missing_word",
                  "hindi_word", "literal_translation", "other"]


class Utterance(BaseModel):
    timestamp: str = Field(description="mm:ss of the caption line the utterance starts on")
    tutor_prompt: str = Field(description="What the tutor/interviewer said just before, if visible, else empty")
    verbatim: str
    corrected: str
    mistakes: list[Mistake]
    is_hinglish: bool
    caption_noise_suspected: bool


class Window(BaseModel):
    learner_utterances: list[Utterance]


def load_videos(max_videos: int | None) -> list[dict]:
    path = DATA / "videos.jsonl"
    if not path.exists():
        sys.exit("No data/videos.jsonl - run fetch_subs.py first.")
    vids = [json.loads(l) for l in path.open()]
    return vids[:max_videos] if max_videos else vids


def pick_sub(video: dict) -> Path | None:
    """Prefer human captions, then English auto captions."""
    files = [DATA / "raw" / f for f in video.get("sub_files", [])]
    order = ["en", "en-IN", "en-orig", "hi"]
    manual = video.get("manual_sub_langs", [])
    ranked = sorted(files, key=lambda f: (f.suffixes[-2][1:] not in manual,
                                          order.index(f.suffixes[-2][1:]) if f.suffixes[-2][1:] in order else 99))
    return ranked[0] if ranked else None


def gemini_windows(video: dict, max_words: int = 350) -> list[dict]:
    """Windows of speaker-labelled turns from gemini_transcribe.py output."""
    path = DATA / "gemini" / f"{video['video_id']}.json"
    if not path.exists():
        return []
    turns = json.loads(path.read_text(encoding="utf-8"))["turns"]
    windows, cur, words = [], [], 0
    for t in turns:
        cur.append(f"[{t['start']}] {t['speaker'].upper()}: {t['text']}")
        words += len(t["text"].split())
        if words >= max_words:
            windows.append({"text": "\n".join(cur)}); cur, words = [], 0
    if cur:
        windows.append({"text": "\n".join(cur)})
    return windows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["captions", "gemini"], default="captions",
                    help="captions = fetch_subs.py output, gemini = gemini_transcribe.py output")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-videos", type=int)
    args = ap.parse_args()

    videos = load_videos(args.max_videos)
    done_path = DATA / "labelled_windows.txt"
    done = set(done_path.read_text().split()) if done_path.exists() else set()

    jobs = []
    for v in videos:
        if args.source == "gemini":
            windows = gemini_windows(v)
        else:
            sub = pick_sub(v)
            windows = chunk(parse_vtt(sub.read_text(encoding="utf-8"))) if sub else []
        for i, c in enumerate(windows):
            key = f"{args.source}:{v['video_id']}#{i}"
            if key not in done:
                jobs.append((key, v, c))

    if args.dry_run:
        words = sum(len(c["text"].split()) for _, _, c in jobs)
        in_tok = len(jobs) * 700 + words * 1.6     # system prompt + caption text
        out_tok = words * 3.0                      # verbatim + corrected + labels
        pin, pout = PRICES.get(MODEL, (0, 0))
        print(f"{len(videos)} videos, {len(jobs)} windows to label, ~{words:,} caption words")
        print(f"Rough cost with {MODEL}: ${(in_tok * pin + out_tok * pout) / 1e6:,.2f} "
              f"(set LABEL_MODEL to change model)")
        for key, v, c in jobs[:1]:
            print(f"\n--- sample window {key} [{v['category']}, tier {v['tier']}] ---\n{c['text'][:1500]}")
        return

    client = anthropic.Anthropic()
    outs = {"A": (DATA / "tierA_learner_utterances.jsonl").open("a", encoding="utf-8"),
            "B": (DATA / "PRIVATE_tierB_learner_utterances.jsonl").open("a", encoding="utf-8")}
    n_utt = 0
    with done_path.open("a") as done_f:
        for k, (key, v, c) in enumerate(jobs, 1):
            try:
                resp = client.messages.parse(
                    model=MODEL, max_tokens=16000,
                    system=SYSTEM.format(category=v["category"].replace("_", " "))
                    + (GEMINI_NOTE if args.source == "gemini" else ""),
                    messages=[{"role": "user", "content": f"Video title: {v['title']}\n\nCaptions:\n{c['text']}"}],
                    output_format=Window,
                    output_config={"effort": "low"},
                )
            except anthropic.RateLimitError:
                print("Rate limited - stopping; re-run to resume."); break
            except anthropic.APIStatusError as e:
                print(f"  ! {key}: API error {e.status_code} {e.message}"); continue
            except anthropic.APIConnectionError:
                print("Connection lost - stopping; re-run to resume."); break
            if resp.stop_reason != "end_turn" or resp.parsed_output is None:
                print(f"  ! {key}: stop_reason={resp.stop_reason}, skipped"); continue

            for u in resp.parsed_output.learner_utterances:
                row = {"video_id": v["video_id"], "url": v["url"], "category": v["category"],
                       "transcript_source": args.source,
                       "tier": v["tier"], "license": v["license"], **u.model_dump()}
                outs[v["tier"]].write(json.dumps(row, ensure_ascii=False) + "\n")
                n_utt += 1
            for f in outs.values():
                f.flush()
            done_f.write(key + "\n"); done_f.flush()
            print(f"[{k}/{len(jobs)}] {key}: {len(resp.parsed_output.learner_utterances)} learner utterances")
    print(f"\nWrote {n_utt} utterances.")


if __name__ == "__main__":
    main()
