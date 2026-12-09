"""Step 2: turn caption text into a labelled learner-English dataset with an LLM
(Gemini or a local Ollama model - see backend/app/llm.py).

For each ~350-word window of a video's captions, the LLM:
  - keeps only the LEARNER's speech (drops tutor / interviewer turns),
  - splits it into utterances,
  - marks real grammar mistakes, gives a corrected version + error types,
  - flags text that is probably a caption mis-hearing rather than a learner mistake.

    python ml/youtube_text/label_utterances.py --dry-run          # count windows + cost estimate, no API calls
    python ml/youtube_text/label_utterances.py --max-videos 5      # small test run
    python ml/youtube_text/label_utterances.py                     # everything (resumable)
    python ml/youtube_text/label_utterances.py --source gemini     # use Gemini transcripts instead

Output (one JSON object per learner utterance):
  data/tierA_learner_utterances.jsonl          Creative Commons sources: OK for training
  data/PRIVATE_tierB_learner_utterances.jsonl  standard license: private eval / analysis only
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from vtt_clean import chunk, parse_vtt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from backend.app import llm  # noqa: E402

DATA = HERE / "data"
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
empty list.
6. Privacy: replace people's personal names in verbatim and corrected with [NAME] \
(keep places, companies, colleges), and list every personal name you saw in the \
window (tutor's and learners') in names_mentioned."""

GEMINI_NOTE = """

This transcript was made by a speech model and already has speaker ids \
(LEARNER_1, LEARNER_2, TUTOR_1, ...). Trust them unless clearly swapped, and copy the \
learner's id into speaker_id. Never merge two learners' turns into one utterance. Treat obvious mis-transcriptions \
the same way as caption errors (caption_noise_suspected)."""


class Mistake(BaseModel):
    original: str
    corrected: str
    type: Literal["tense", "article", "preposition", "subject_verb_agreement",
                  "word_order", "word_choice", "plural", "pronoun", "missing_word",
                  "hindi_word", "literal_translation", "other"]


class Utterance(BaseModel):
    timestamp: str = Field(description="mm:ss of the caption line the utterance starts on")
    speaker_id: str = Field(
        description="learner id from the transcript, e.g. learner_2; 'learner_1' if there are no ids")
    tutor_prompt: str = Field(description="What the tutor/interviewer said just before, if visible, else empty")
    verbatim: str
    corrected: str
    mistakes: list[Mistake]
    is_hinglish: bool
    caption_noise_suspected: bool


class Window(BaseModel):
    learner_utterances: list[Utterance]
    names_mentioned: list[str] = Field(default_factory=list,
                                       description="every personal name of a person seen in this window")


def redact_names(text: str, names: list[str]) -> str:
    """Replace personal names with [NAME] - a code safety net on top of the LLM's own redaction.

    Whole words only. A full name matches in any case ("simran khan")
    a single part of a
    multi-word name matches only when capitalised ("Simran"), so ordinary words that are also
    names ("will", "rose") survive. Every other character - including the learner's grammar
    mistakes - is left exactly as it was.
    """
    def sub(pattern: str, s: str, flags: int = 0) -> str:
        return re.sub(rf"(?<![\w\[]){pattern}(?![\w\]])", "[NAME]", s, flags=flags)

    full = sorted({n.strip() for n in names if n.strip() and n.strip() != "[NAME]"}, key=len, reverse=True)
    for name in full:
        text = sub(r"\s+".join(map(re.escape, name.split())), text, re.IGNORECASE)
    parts = sorted({p for n in full for p in n.split() if len(p) > 1}, key=len, reverse=True)
    for part in parts:
        text = sub(re.escape(part[0].upper() + part[1:].lower()), text)
    return text


def rows_for_window(window: Window, video: dict, source: str) -> list[dict]:
    """Dataset rows for one labelled window; verbatim is kept as-is apart from name redaction."""
    rows = []
    for u in window.learner_utterances:
        utt = u.model_dump()
        for field in ("verbatim", "corrected", "tutor_prompt"):
            utt[field] = redact_names(utt[field], window.names_mentioned)
        rows.append({"video_id": video["video_id"], "url": video["url"], "category": video["category"],
                     "transcript_source": source,
                     # globally unique speaker: use it to split train/test BY SPEAKER
                     "speaker_key": f"{video['video_id']}:{u.speaker_id}",
                     "tier": video["tier"], "license": video["license"], **utt})
    return rows


def load_videos(max_videos: int | None) -> list[dict]:
    path = DATA / "videos.jsonl"
    if not path.exists():
        sys.exit("No data/videos.jsonl - run fetch_subs.py first.")
    vids = [json.loads(line) for line in path.open()]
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
        sid = t.get("speaker_id") or t["speaker"]   # older files have no speaker_id
        cur.append(f"[{t['start']}] {sid.upper()}: {t['text']}")
        words += len(t["text"].split())
        if words >= max_words:
            windows.append({"text": "\n".join(cur)})
            cur, words = [], 0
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
        print(f"{len(videos)} videos, {len(jobs)} windows to label (= LLM requests), ~{words:,} words")
        print(f"About {in_tok / 1e3:,.0f}k input + {out_tok / 1e3:,.0f}k output tokens. "
              f"Gemini free tier: mind the requests-per-day limit.")
        for key, v, c in jobs[:1]:
            print(f"\n--- sample window {key} [{v['category']}, tier {v['tier']}] ---\n{c['text'][:1500]}")
        return

    outs = {"A": (DATA / "tierA_learner_utterances.jsonl").open("a", encoding="utf-8"),
            "B": (DATA / "PRIVATE_tierB_learner_utterances.jsonl").open("a", encoding="utf-8")}
    n_utt = 0
    with done_path.open("a") as done_f:
        for k, (key, v, c) in enumerate(jobs, 1):
            try:
                window = llm.structured(
                    system=SYSTEM.format(category=v["category"].replace("_", " "))
                    + (GEMINI_NOTE if args.source == "gemini" else ""),
                    messages=[{"role": "user", "content": f"Video title: {v['title']}\n\nCaptions:\n{c['text']}"}],
                    schema=Window,
                )
            except llm.LLMError as e:
                if e.status in (429, 500):   # quota hit or bad key: stop, re-run later resumes
                    print(f"Stopping: {e}")
                    break
                print(f"  ! {key}: {e}")
                continue

            for row in rows_for_window(window, v, args.source):
                outs[v["tier"]].write(json.dumps(row, ensure_ascii=False) + "\n")
                n_utt += 1
            for f in outs.values():
                f.flush()
            done_f.write(key + "\n")
            done_f.flush()
            print(f"[{k}/{len(jobs)}] {key}: {len(window.learner_utterances)} learner utterances")
    print(f"\nWrote {n_utt} utterances.")


if __name__ == "__main__":
    main()
