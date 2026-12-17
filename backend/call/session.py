"""One call's state and its slow feedback loop. No Pipecat imports, so it is testable offline.

For each finished learner turn the bot calls `CallSession.on_user_turn(text, pcm, rate)`.
That returns at once; in the background we
  1. re-transcribe the turn's audio with Whisper (verbatim prompt + word timings, the same
     `asr.transcribe` the rest of the app uses) for fluency metrics and a mistake-keeping transcript,
  2. ask `tutor.analyze_turn` for ranked corrections,
  3. send a `feedback_card` message to the browser and keep it for the after-call report.
The call itself (STT -> reply LLM -> TTS) never waits for any of this.
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import time
import uuid
import wave
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from backend.app import asr, llm, tutor
from backend.app.patterns import IMPACT_ORDER, mistake_key, same_pattern

log = logging.getLogger(__name__)

Send = Callable[[dict], Awaitable[None]]
OnRepeat = Callable[[dict], Awaitable[None]]
MAX_HISTORY_TURNS = 10
MIN_TURN_SECS = 0.4          # shorter audio is a cough or "hm": skip the analysis


def write_wav(path: str, pcm: bytes, sample_rate: int) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)       # Pipecat audio is 16-bit PCM
        w.setframerate(sample_rate)
        w.writeframes(pcm)




REPLY_CONTEXT_MESSAGES = 16   # the reply model sees the last 8 exchanges; its system prompt has the rest


def trim_messages(messages: list, keep: int = REPLY_CONTEXT_MESSAGES) -> list:
    """The last `keep` messages of the call's LLM context, starting on a learner (user) message.

    Every reply resends the whole context, so an untrimmed 30-turn call pays for 30 turns on each
    sentence (R12). MISTAKES SO FAR and LEARNER HISTORY live in the system prompt, so dropping old
    turns loses nothing the tutor needs. Gemini requires the history to open with a user turn.
    Non-dict entries (provider-specific messages, e.g. Gemini thought signatures) are kept in place.
    """
    if len(messages) <= keep:
        return messages
    tail = messages[-keep:]
    for i, m in enumerate(tail):
        if isinstance(m, dict) and m.get("role") == "user":
            return tail[i:]
    return messages[-1:]


class AudioRing:
    """The last `max_secs` of 16-bit mono input audio, so a turn can be cut out by time."""

    def __init__(self, max_secs: float = 90.0):
        self.max_secs = max_secs
        self.chunks: deque[tuple[float, bytes, int]] = deque()   # (arrival time, pcm, rate)

    def add(self, pcm: bytes, sample_rate: int, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.chunks.append((now, pcm, sample_rate))
        while self.chunks and now - self.chunks[0][0] > self.max_secs:
            self.chunks.popleft()

    def slice(self, start: float, end: float) -> tuple[bytes, int]:
        parts = [(pcm, rate) for t, pcm, rate in self.chunks if start <= t <= end]
        if not parts:
            return b"", 16000
        return b"".join(p for p, _ in parts), parts[-1][1]


@dataclass
class CallSession:
    send: Send
    on_repeat: OnRepeat | None = None        # called once per mistake the learner repeats
    scenario: str = "free_talk"
    level: str = "intermediate"
    keep_audio: bool = False                 # learner opted in to saving turn audio
    audio_dir: str = "data/calls"
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    history: list[dict] = field(default_factory=list)
    cards: list[dict] = field(default_factory=list)
    _tasks: set[asyncio.Task] = field(default_factory=set)
    _turn_no: int = 0
    mistake_counts: dict[str, int] = field(default_factory=dict)
    nudged: list[dict] = field(default_factory=list)
    latencies: list[dict] = field(default_factory=list)   # per learner turn, see latency.py
    _patterns: list[tuple[str, dict]] = field(default_factory=list)   # (key, first mistake seen)
    replies: dict[int, str] = field(default_factory=dict)   # learner turn number -> the tutor's reply to it

    def pattern_key(self, m: dict) -> str:
        """Stable key for a mistake pattern within this call (fuzzy-matched, see same_pattern)."""
        for key, first in self._patterns:
            if same_pattern(m, first):
                return key
        key = mistake_key(m)
        self._patterns.append((key, m))
        return key
    _asr_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    # ---- conversation history (shared context for the feedback model) ----
    def add_assistant(self, text: str) -> None:
        if text.strip():
            self.history.append({"role": "assistant", "content": text.strip()})
            del self.history[:-2 * MAX_HISTORY_TURNS]
            if self._turn_no:           # not the greeting: the reply to the latest learner turn
                prev = self.replies.get(self._turn_no)
                self.replies[self._turn_no] = f"{prev} {text.strip()}" if prev else text.strip()

    # ---- slow loop ----
    def on_user_turn(self, text: str, pcm: bytes, sample_rate: int) -> asyncio.Task | None:
        """Start background feedback for a finished learner turn; never blocks the call."""
        text = (text or "").strip()
        if not text:
            return None
        self._turn_no += 1
        context = list(self.history)       # what was said before this turn
        self.history.append({"role": "user", "content": text})
        del self.history[:-2 * MAX_HISTORY_TURNS]
        task = asyncio.create_task(self._feedback(self._turn_no, text, pcm, sample_rate, context))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _feedback(self, turn: int, text: str, pcm: bytes, rate: int, context: list[dict]) -> None:
        t0 = time.perf_counter()
        card: dict = {"type": "feedback_card", "turn": turn, "transcript": text}
        try:
            verbatim, fluency = await self._whisper(turn, pcm, rate)
            card["verbatim"] = verbatim
            card["fluency"] = fluency
            fb = await asyncio.to_thread(tutor.analyze_turn, context, verbatim or text, self.scenario,
                                         self.known_rules())
            card.update(corrected_sentence=fb.corrected_sentence, natural_version=fb.natural_version,
                        mistakes=[m.model_dump() for m in fb.mistakes],
                        top=[m.model_dump() for m in fb.mistakes[:tutor.CARD_LIMIT]])
        except llm.LLMError as e:
            card.update(type="feedback_error", error=str(e))
        except Exception as e:  # noqa: BLE001 - feedback must never break the call
            log.exception("feedback failed")
            card.update(type="feedback_error", error=f"Feedback failed: {e}")
        card["feedback_ms"] = round((time.perf_counter() - t0) * 1000)
        if card["type"] == "feedback_card":
            self.cards.append(card)
            await self._track_repeats(card["mistakes"])
        await self.send(card)

    async def _track_repeats(self, mistakes: list[dict]) -> None:
        """Count each mistake; the 2nd time one appears, ask the tutor to name it (once per call).
        At most one nudge per turn, so the tutor never stacks two corrections in one reply; another
        repeated pattern is nudged the next time it comes back. `mistakes` arrive ranked by impact."""
        nudged_keys = {self.pattern_key(m) for m in self.nudged}
        nudged_this_turn = False
        seen_this_turn: set[str] = set()
        for m in mistakes:
            if m.get("type") == "hindi_word":
                continue                       # the lifeline handles Hindi words, not a correction
            key = self.pattern_key(m)
            if key in seen_this_turn:
                continue                       # listed twice in one card: still one occurrence
            seen_this_turn.add(key)
            self.mistake_counts[key] = self.mistake_counts.get(key, 0) + 1
            if self.mistake_counts[key] >= 2 and key not in nudged_keys and not nudged_this_turn:
                nudged_this_turn = True
                nudged_keys.add(key)
                self.nudged.append(m)
                if self.on_repeat:
                    try:
                        await self.on_repeat(m)
                    except Exception:  # noqa: BLE001
                        log.exception("on_repeat failed")

    async def _whisper(self, turn: int, pcm: bytes, rate: int) -> tuple[str, dict | None]:
        """Verbatim transcript + fluency from the turn audio, or ("", None) if there is none."""
        if len(pcm) < MIN_TURN_SECS * rate * 2:
            return "", None
        if self.keep_audio:
            os.makedirs(os.path.join(self.audio_dir, self.session_id), exist_ok=True)
            path = os.path.join(self.audio_dir, self.session_id, f"turn_{turn:03d}.wav")
        else:
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
        try:
            write_wav(path, pcm, rate)
            async with self._asr_lock:     # one Whisper run at a time; it is CPU bound
                result = await asyncio.to_thread(asr.transcribe, path)
            return result["text"], result["fluency"]
        finally:
            if not self.keep_audio:
                os.unlink(path)

    def known_rules(self) -> list[str]:
        """Rule names seen so far in this call, most frequent first (max 15, for the prompt)."""
        seen: dict[str, int] = {}
        for card in self.cards:
            for m in card.get("mistakes", []):
                if m.get("rule"):
                    seen[m["rule"]] = seen.get(m["rule"], 0) + 1
        return sorted(seen, key=lambda r: -seen[r])[:15]

    def summary(self) -> dict:
        """After-call summary, built only from the feedback cards."""
        grouped: dict[str, dict] = {}
        for card in self.cards:
            for key in {self.pattern_key(m): m for m in card.get("mistakes", [])}.items():
                key, m = key
                g = grouped.setdefault(key, {**m, "count": 0})
                g["count"] += 1
                if IMPACT_ORDER.get(m.get("impact"), 1) < IMPACT_ORDER.get(g.get("impact"), 1):
                    g["impact"] = m["impact"]
        top = sorted(grouped.values(), key=lambda g: (-g["count"], IMPACT_ORDER.get(g.get("impact"), 1)))
        fl = [c["fluency"] for c in self.cards if c.get("fluency")]
        fluency = None
        if fl:
            fluency = {
                "avg_words_per_minute": round(sum(f.get("words_per_minute", 0) for f in fl) / len(fl)),
                **{k: sum(f.get(k, 0) for f in fl) for k in ("pause_count", "fillers", "self_corrections")},
            }
        return {
            "type": "call_summary",
            "session_id": self.session_id,
            "turns": len(self.cards),
            "top_mistakes": top[:5],
            "other_mistakes": len(top[5:]),
            "sentences": [{"said": c.get("verbatim") or c["transcript"],
                           "natural": c.get("natural_version", ""),
                           "ok": not c.get("mistakes")} for c in self.cards],
            "fluency": fluency,
            "repeated": [{"original": m["original"], "corrected": m["corrected"]} for m in self.nudged],
        }

    async def warm_up(self) -> None:
        """Load Whisper in the background when the call connects, so the first card isn't slow.
        Nothing to load when feedback uses Scribe (Whisper then loads only if Scribe fails)."""
        if asr.engine() == "whisper":
            await asyncio.to_thread(asr.get_model)

    async def drain(self, timeout: float = 30.0) -> None:
        """Wait for feedback still running (e.g. before building the report)."""
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=timeout)
