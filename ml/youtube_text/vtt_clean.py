"""Turn YouTube .vtt captions into clean, de-duplicated, timestamped text chunks.

YouTube auto-captions repeat each line in the next cue ("rolling" captions) and carry
word-timing tags like <00:00:01.120><c> word</c>. This removes both.
"""
import re
from dataclasses import dataclass

TIME = r"(\d+):(\d{2}):(\d{2})\.(\d{3})"
CUE_RE = re.compile(TIME + r" --> " + TIME)
TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Line:
    start: float
    text: str


def _secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_vtt(vtt: str) -> list[Line]:
    """Return caption lines in order, each only once, with its start time."""
    lines: list[Line] = []
    last = ""
    start = 0.0
    for raw in vtt.splitlines():
        m = CUE_RE.search(raw)
        if m:
            start = _secs(*m.groups()[:4])
            continue
        if not raw.strip() or raw.strip().isdigit() or raw.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        text = TAG_RE.sub("", raw).replace("&nbsp;", " ").replace("&amp;", "&")
        text = re.sub(r"\s+", " ", text).strip()
        if not text or text == last or text in ("[Music]", "[Applause]"):
            continue
        full = text
        # Rolling captions: a new line sometimes repeats the previous one as a prefix.
        if last and text.startswith(last + " "):
            text = text[len(last):].strip()
        lines.append(Line(start, text))
        last = full
    return lines


def chunk(lines: list[Line], max_words: int = 350) -> list[dict]:
    """Group lines into windows of ~max_words for the LLM, keeping timestamps inline."""
    chunks, cur, words = [], [], 0
    for ln in lines:
        cur.append(f"[{int(ln.start // 60):02d}:{int(ln.start % 60):02d}] {ln.text}")
        words += len(ln.text.split())
        if words >= max_words:
            chunks.append({"start": _first_ts(cur), "text": "\n".join(cur)})
            cur, words = [], 0
    if cur:
        chunks.append({"start": _first_ts(cur), "text": "\n".join(cur)})
    return chunks


def _first_ts(cur: list[str]) -> str:
    return cur[0][1:6]
