"""Never read the reply model's reasoning aloud.

Pipecat already keeps Gemini's real thought parts out of the speech (they become LLMThoughtTextFrame). But once
in R11 Flash-Lite wrote its reasoning as the answer itself ("Thinking Process: 1. **Analyze the user's input:**
…") and the tutor spoke it. ReplyGuard sits between the LLM and the TTS, holds each reply's text until the
first sentence is complete (the TTS waits for a sentence anyway, so this adds no delay), and drops the whole
reply if it reads like reasoning, saying a short line instead.

It also covers the opposite failure: a reply with no text at all (Gemini returned 0 tokens for 2 of 11 replies
in R12), which would leave the learner in silence. After an empty reply it waits EMPTY_GRACE_SECS and then asks
the learner to repeat, unless a new reply has started meanwhile: a failed request (e.g. a Groq 429) also ends
empty, and the failover re-run starts at once, so that case is not mistaken for silence.

`looks_like_reasoning` is the pure check (unit-tested); the Pipecat processor is built lazily.
"""
from __future__ import annotations

import asyncio
import re

FALLBACK = "Sorry, I lost my train of thought. Could you say that once more?"
EMPTY_FALLBACK = "Could you say that again?"
EMPTY_GRACE_SECS = 1.0       # a failover re-run starts well within this
HOLD_CHARS = 80              # decide by then even without a sentence end

# A spoken tutor reply is plain text (the prompt forbids markdown and lists) and talks to the learner,
# never about "the user". Reasoning dumps have headings, bold, numbered steps and meta talk.
_REASONING = re.compile(
    r"thinking process|\*\*|^\s*#{1,6}\s|^\s*\d+\.\s|\bthe user('s)?\b|\bconstraint\s*\d|"
    r"identify (the )?(errors|mistakes)|analy[sz]e the (user|learner|input)",
    re.I | re.M)
_SENTENCE_END = re.compile(r"[.!?](\s|$)")


def looks_like_reasoning(text: str) -> bool:
    return bool(_REASONING.search(text))


def ready_to_decide(text: str) -> bool:
    """Enough of the reply is in to judge it: a finished sentence, or HOLD_CHARS characters."""
    return len(text) >= HOLD_CHARS or bool(_SENTENCE_END.search(text))


def make_reply_guard(empty_grace_secs: float = EMPTY_GRACE_SECS):
    from loguru import logger
    from pipecat.frames.frames import (
        InterruptionFrame,
        LLMFullResponseEndFrame,
        LLMFullResponseStartFrame,
        LLMTextFrame,
        TTSSpeakFrame,
    )
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    class ReplyGuard(FrameProcessor):
        def __init__(self):
            super().__init__()
            self._empty_task: asyncio.Task | None = None
            self._reset()

        def _reset(self):
            self.held: list = []           # LLMTextFrames not yet released
            self.mode = "pass"             # pass | hold | drop
            self.spoke = False             # this reply produced something to say

        def _cancel_empty_fallback(self):
            task = self._empty_task
            if task and not task.done():
                task.cancel()
            self._empty_task = None

        async def _say_after_grace(self, direction):
            if empty_grace_secs:
                await asyncio.sleep(empty_grace_secs)
            logger.warning("reply model returned no text; asking the learner to repeat")
            await self.push_frame(TTSSpeakFrame(text=EMPTY_FALLBACK), direction)

        async def _decide(self, direction):
            text = "".join(f.text for f in self.held)
            self.spoke = self.spoke or bool(text.strip())
            if looks_like_reasoning(text):
                logger.warning(f"reply looked like reasoning, not spoken: {text[:120]!r}")
                self.held, self.mode = [], "drop"
                await self.push_frame(TTSSpeakFrame(text=FALLBACK), direction)
                return
            for f in self.held:
                await self.push_frame(f, direction)
            self.held, self.mode = [], "pass"

        async def process_frame(self, frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if direction != FrameDirection.DOWNSTREAM:
                await self.push_frame(frame, direction)
                return
            if isinstance(frame, InterruptionFrame):
                self._cancel_empty_fallback()
                self._reset()
            elif isinstance(frame, LLMFullResponseStartFrame):
                self._cancel_empty_fallback()      # a new reply (e.g. the failover re-run) is coming
                self._reset()
                self.mode = "hold"
            elif isinstance(frame, LLMTextFrame) and self.mode != "pass":
                if self.mode == "drop":
                    return
                self.held.append(frame)
                if ready_to_decide("".join(f.text for f in self.held)):
                    await self._decide(direction)
                return
            elif isinstance(frame, LLMFullResponseEndFrame):
                undecided = self.mode == "hold"        # nothing released yet: decide on what is held
                if undecided:
                    await self._decide(direction)      # a short reply that never reached a sentence end
                if undecided and not self.spoke:
                    if empty_grace_secs:
                        self._empty_task = asyncio.create_task(self._say_after_grace(direction))
                    else:
                        await self._say_after_grace(direction)
                self._reset()
            await self.push_frame(frame, direction)

    return ReplyGuard()
