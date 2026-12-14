"""ReplyGuard: reasoning text from the reply model is never spoken (R11 run 6)."""
import asyncio

from pipecat.frames.frames import (
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSSpeakFrame,
)
from pipecat.tests.utils import SleepFrame, run_test

from backend.call.reply_guard import (
    EMPTY_FALLBACK,
    FALLBACK,
    looks_like_reasoning,
    make_reply_guard,
    ready_to_decide,
)

LEAKED = ("Thinking Process:\n1.  **Analyze the user's input:** \"Three months I am learning English for my job.\"\n"
          "2.  **Identify errors based on rules & persona:**")
NORMAL = ["Oh, you've been learning English for three months for your job? How's it going?",
          "By the way, we say 'for three months', not 'since three months'.",
          "Nice! What did your manager say about the deadline?",
          "That sounds busy. Did you finish everything on time?"]


def test_detects_the_r11_leak_and_passes_normal_replies():
    assert looks_like_reasoning(LEAKED)
    assert looks_like_reasoning("**Formulate the response:** keep it short")
    assert not any(looks_like_reasoning(t) for t in NORMAL)


def test_ready_to_decide_after_a_sentence_or_enough_text():
    assert not ready_to_decide("Oh, you've been")
    assert ready_to_decide("Oh, you went to the office? ")
    assert ready_to_decide("x" * 80)


def texts(frames, kind):
    return [f.text for f in frames if type(f) is kind]


def run(chunks):
    frames = [LLMFullResponseStartFrame(), *(LLMTextFrame(text=c) for c in chunks), LLMFullResponseEndFrame()]
    down, _ = asyncio.run(run_test(make_reply_guard(), frames_to_send=frames))
    return down


def test_normal_reply_passes_through_unchanged_and_in_order():
    down = run(["Oh, you went ", "to the office? ", "How was it?"])
    assert texts(down, LLMTextFrame) == ["Oh, you went ", "to the office? ", "How was it?"]
    assert not texts(down, TTSSpeakFrame)
    assert isinstance(down[-1], LLMFullResponseEndFrame)


def test_reasoning_reply_is_dropped_and_a_short_line_is_spoken_instead():
    down = run(["Thinking Process:\n", "1.  **Analyze the user's input:** ", "the learner said. ", "More steps."])
    assert texts(down, LLMTextFrame) == []
    assert texts(down, TTSSpeakFrame) == [FALLBACK]


def test_short_reply_without_a_sentence_end_is_still_released():
    assert texts(run(["Nice"]), LLMTextFrame) == ["Nice"]


def run_frames(frames, grace=0.0):
    down, _ = asyncio.run(run_test(make_reply_guard(empty_grace_secs=grace), frames_to_send=frames))
    return down


def test_empty_reply_asks_the_learner_to_repeat():
    down = run_frames([LLMFullResponseStartFrame(), LLMTextFrame(text="  "), LLMFullResponseEndFrame()])
    assert texts(down, TTSSpeakFrame) == [EMPTY_FALLBACK]
    down = run_frames([LLMFullResponseStartFrame(), LLMFullResponseEndFrame()])
    assert texts(down, TTSSpeakFrame) == [EMPTY_FALLBACK]


def test_empty_reply_followed_by_a_retry_is_not_treated_as_silence():
    # A failed request (e.g. Groq 429) ends empty; the failover re-run starts within the grace period.
    down = run_frames([LLMFullResponseStartFrame(), LLMFullResponseEndFrame(),
                       LLMFullResponseStartFrame(), LLMTextFrame(text="Hi Test! How was your day?"),
                       LLMFullResponseEndFrame(), SleepFrame(sleep=0.3)], grace=0.2)
    assert texts(down, TTSSpeakFrame) == []
    assert texts(down, LLMTextFrame) == ["Hi Test! How was your day?"]


def test_empty_reply_without_a_retry_speaks_after_the_grace_period():
    down = run_frames([LLMFullResponseStartFrame(), LLMFullResponseEndFrame(), SleepFrame(sleep=0.3)], grace=0.1)
    assert texts(down, TTSSpeakFrame) == [EMPTY_FALLBACK]
