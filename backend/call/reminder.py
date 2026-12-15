"""Spoken "repeat" reminders, made deterministic.

When the learner repeats a mistake, the tutor should name the right form once ("By the way, we say
'for three months', not 'since three months'."). Asking the reply LLM to do it was unreliable: with the
reminder in its system prompt it complied 0-1 times in 5, and as the last message 0-5 times in 8
depending on wording (research log R10). So the bot speaks the sentence itself, right before the
model's next reply, and the model's own reply follows it.

It is also a short drill ("say it again"): the reminder ends with "Can you say it once?", the model's own reply
in that turn is not spoken (so the tutor asks one thing, not two), and the next reply gets a one-time DRILL
section in its system prompt (`tutor.drill_section`): praise in a few words if they said it, else model it once
more, then carry on. Saying a correct form out loud sticks better than only hearing a recast.

ReminderQueue is the pure logic (unit-tested). ReminderSpeaker is the thin Pipecat processor that sits
between the LLM and TTS and injects the sentence when the armed reply starts.

The sentence never passes through the LLM, so it reaches the browser as RTVI `bot-tts-text`, not
`bot-transcription` (LLM text only). Captions must use `bot-tts-text` or the reminder looks unspoken (R11).
"""
from __future__ import annotations

import re


def _phrase(text: str) -> str:
    """Mid-sentence form: "Since three months." -> "since three months" (keeps "I", acronyms)."""
    t = text.strip().rstrip(".!?,;:")
    if len(t) > 1 and t[0].isupper() and not t[1].isupper() and not t.startswith(("I ", "I'")):
        t = t[0].lower() + t[1:]
    return t


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def drillable(original: str, corrected: str) -> bool:
    """Worth a spoken "we say X, not Y. Can you say it once?": a swap or an insertion ("since" -> "for",
    "new design" -> "the new design"). Not a pure deletion: the fix only drops words, so X is empty or a
    fragment of what they said ("we say '', not 'and'", live call 2026-12-15)."""
    o, c = _words(original), _words(corrected)
    if not c or o == c:
        return False
    it = iter(o)
    is_deletion = len(c) < len(o) and all(w in it for w in c)    # c is a subsequence of o
    return not is_deletion


def reminder_sentence(original: str, corrected: str) -> str:
    return f"By the way, we say '{_phrase(corrected)}', not '{_phrase(original)}'. Can you say it once?"


class ReminderQueue:
    """At most one pending reminder. It is armed when the learner's next turn ends, so a reminder that
    arrives while the tutor is mid-reply waits for the following reply, then it is taken exactly once.

    Drill states after it is taken: "asked" (the reminder reply: its LLM text is dropped) -> "waiting"
    (the learner's answer; the next reply sees the DRILL section) -> None after that reply ends."""

    def __init__(self) -> None:
        self.pending: str | None = None
        self.pending_phrase: str | None = None
        self.armed = False
        self.drill: str | None = None          # the phrase the learner was asked to say
        self.drill_state: str | None = None    # None | "asked" | "waiting"

    def queue(self, original: str, corrected: str) -> None:
        self.pending, self.armed = reminder_sentence(original, corrected), False
        self.pending_phrase = _phrase(corrected)

    def on_user_turn_end(self) -> None:
        if self.pending:
            self.armed = True

    def take_for_reply(self) -> str | None:
        """Called when a tutor reply starts: the sentence to speak first, if one is armed. Starts the drill."""
        self.end_ask()                             # a new reply: the previous drill question is over
        if not (self.armed and self.pending):
            return None
        sentence, self.pending, self.armed = self.pending, None, False
        self.drill, self.drill_state, self.pending_phrase = self.pending_phrase, "asked", None
        return sentence

    @property
    def dropping_reply(self) -> bool:
        """The model's own text in this reply is not spoken: the drill question is the whole turn."""
        return self.drill_state == "asked"

    def end_ask(self) -> None:
        """The drill question is over even without its reply's end (barge-in, or a reply that never ended),
        so a later reply is never muted by mistake."""
        if self.drill_state == "asked":
            self.drill_state = "waiting"

    def on_reply_end(self) -> bool:
        """A tutor reply ended. Returns True when the DRILL prompt section must change (it ends)."""
        if self.drill_state == "asked":
            self.drill_state = "waiting"           # the next reply answers the learner's attempt
            return False
        if self.drill_state == "waiting":
            self.drill, self.drill_state = None, None
            return True
        return False


def make_reminder_speaker(queue: ReminderQueue, on_drill_change=None):
    """Pipecat processor (built lazily so this module imports without Pipecat).
    on_drill_change: async callable, run when the DRILL prompt section starts or ends (bot refreshes the prompt)."""
    from loguru import logger
    from pipecat.frames.frames import (
        InterruptionFrame,
        LLMFullResponseEndFrame,
        LLMFullResponseStartFrame,
        LLMTextFrame,
        TTSSpeakFrame,
    )
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    class ReminderSpeaker(FrameProcessor):
        async def process_frame(self, frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if direction != FrameDirection.DOWNSTREAM:
                await self.push_frame(frame, direction)
                return
            if isinstance(frame, LLMFullResponseStartFrame):
                logger.debug(f"reply starts; reminder pending={queue.pending!r} armed={queue.armed}")
                sentence = queue.take_for_reply()
                if sentence:
                    logger.info(f"speaking reminder: {sentence}")
                    await self.push_frame(TTSSpeakFrame(text=sentence), direction)
                    if on_drill_change:
                        await on_drill_change()
            elif queue.dropping_reply and isinstance(frame, (LLMTextFrame, TTSSpeakFrame)):
                return                       # the model's own reply (or a guard line) in the drill turn
            elif isinstance(frame, LLMFullResponseEndFrame):
                if queue.on_reply_end() and on_drill_change:
                    await on_drill_change()
            elif isinstance(frame, InterruptionFrame):
                queue.end_ask()
            await self.push_frame(frame, direction)

    return ReminderSpeaker()
