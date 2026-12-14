"""Spoken "repeat" reminders, made deterministic.

When the learner repeats a mistake, the tutor should name the right form once ("By the way, we say
'for three months', not 'since three months'."). Asking the reply LLM to do it was unreliable: with the
reminder in its system prompt it complied 0-1 times in 5, and as the last message 0-5 times in 8
depending on wording (research log R10). So the bot speaks the sentence itself, right before the
model's next reply, and the model's own reply follows it.

ReminderQueue is the pure logic (unit-tested). ReminderSpeaker is the thin Pipecat processor that sits
between the LLM and TTS and injects the sentence when the armed reply starts.

The sentence never passes through the LLM, so it reaches the browser as RTVI `bot-tts-text`, not
`bot-transcription` (LLM text only). Captions must use `bot-tts-text` or the reminder looks unspoken (R11).
"""
from __future__ import annotations


def _phrase(text: str) -> str:
    """Mid-sentence form: "Since three months." -> "since three months" (keeps "I", acronyms)."""
    t = text.strip().rstrip(".!?,;:")
    if len(t) > 1 and t[0].isupper() and not t[1].isupper() and not t.startswith(("I ", "I'")):
        t = t[0].lower() + t[1:]
    return t


def reminder_sentence(original: str, corrected: str) -> str:
    return f"By the way, we say '{_phrase(corrected)}', not '{_phrase(original)}'."


class ReminderQueue:
    """At most one pending reminder. It is armed when the learner's next turn ends, so a reminder that
    arrives while the tutor is mid-reply waits for the following reply, then it is taken exactly once."""

    def __init__(self) -> None:
        self.pending: str | None = None
        self.armed = False

    def queue(self, original: str, corrected: str) -> None:
        self.pending, self.armed = reminder_sentence(original, corrected), False

    def on_user_turn_end(self) -> None:
        if self.pending:
            self.armed = True

    def take_for_reply(self) -> str | None:
        """Called when a tutor reply starts: the sentence to speak first, if one is armed."""
        if not (self.armed and self.pending):
            return None
        sentence, self.pending, self.armed = self.pending, None, False
        return sentence


def make_reminder_speaker(queue: ReminderQueue):
    """Pipecat processor (built lazily so this module imports without Pipecat)."""
    from loguru import logger
    from pipecat.frames.frames import LLMFullResponseStartFrame, TTSSpeakFrame
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    class ReminderSpeaker(FrameProcessor):
        async def process_frame(self, frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if direction == FrameDirection.DOWNSTREAM and isinstance(frame, LLMFullResponseStartFrame):
                logger.debug(f"reply starts; reminder pending={queue.pending!r} armed={queue.armed}")
                sentence = queue.take_for_reply()
                if sentence:
                    logger.info(f"speaking reminder: {sentence}")
                    await self.push_frame(TTSSpeakFrame(text=sentence), direction)
            await self.push_frame(frame, direction)

    return ReminderSpeaker()
