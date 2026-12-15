"""Spoken repeat reminders: wording and the queue -> arm -> take-once logic (no Pipecat needed)."""
from backend.call.reminder import ReminderQueue, reminder_sentence


def test_reminder_sentence_reads_naturally_mid_sentence():
    assert reminder_sentence("Since three months", "For three months.") == \
        "By the way, we say 'for three months', not 'since three months'. Can you say it once?"
    assert reminder_sentence("I am having two doubts", "I have two questions") == \
        "By the way, we say 'I have two questions', not 'I am having two doubts'. Can you say it once?"
    assert reminder_sentence("HR told me", "HR told me") .startswith("By the way, we say 'HR")


def test_reminder_waits_for_next_learner_turn_then_is_taken_once():
    q = ReminderQueue()
    assert q.take_for_reply() is None
    q.queue("Since three months", "For three months")
    assert q.take_for_reply() is None          # tutor reply already under way: not this one
    q.on_user_turn_end()
    assert q.take_for_reply() == ("By the way, we say 'for three months', not 'since three months'. "
                                  "Can you say it once?")
    assert q.take_for_reply() is None          # only once
    q.on_user_turn_end()
    assert q.take_for_reply() is None


def test_newer_reminder_replaces_an_unspoken_one():
    q = ReminderQueue()
    q.queue("since two years", "for two years")
    q.queue("he don't", "he doesn't")
    q.on_user_turn_end()
    assert "he doesn't" in q.take_for_reply()


def test_drill_mutes_the_reminder_reply_then_coaches_the_next_one_then_ends():
    q = ReminderQueue()
    q.queue("Since three months", "For three months.")
    q.on_user_turn_end()
    assert q.take_for_reply().endswith("Can you say it once?")
    assert q.drill == "for three months" and q.dropping_reply          # the model's own reply is not spoken
    assert q.on_reply_end() is False                                    # reminder reply over: wait for the attempt
    assert q.drill_state == "waiting" and not q.dropping_reply
    q.on_user_turn_end()
    assert q.take_for_reply() is None and q.drill == "for three months"  # the next reply sees the DRILL section
    assert q.on_reply_end() is True                                     # ...and then the section is removed
    assert q.drill is None and q.drill_state is None
    assert q.on_reply_end() is False


def test_barge_in_or_a_missing_reply_end_never_mutes_a_later_reply():
    q = ReminderQueue()
    q.queue("since two years", "for two years")
    q.on_user_turn_end()
    q.take_for_reply()
    q.end_ask()                                                         # learner interrupted the question
    assert not q.dropping_reply and q.drill_state == "waiting"
    q2 = ReminderQueue()
    q2.queue("since two years", "for two years")
    q2.on_user_turn_end()
    q2.take_for_reply()
    q2.take_for_reply()                                                 # next reply started, no end seen
    assert not q2.dropping_reply


def test_speaker_drops_the_models_text_in_the_drill_turn_and_refreshes_the_prompt_twice():
    import asyncio

    from pipecat.frames.frames import LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame, TTSSpeakFrame
    from pipecat.tests.utils import run_test

    from backend.call.reminder import make_reminder_speaker

    q = ReminderQueue()
    q.queue("Since three months", "For three months")
    q.on_user_turn_end()
    changes = []

    async def changed():
        changes.append(q.drill)

    frames = [LLMFullResponseStartFrame(), LLMTextFrame(text="Oh nice. What else?"), LLMFullResponseEndFrame(),
              LLMFullResponseStartFrame(), LLMTextFrame(text="Perfect! How was work?"), LLMFullResponseEndFrame()]
    down, _ = asyncio.run(run_test(make_reminder_speaker(q, on_drill_change=changed), frames_to_send=frames))
    spoken = [f.text for f in down if isinstance(f, (TTSSpeakFrame, LLMTextFrame))]
    assert spoken == ["By the way, we say 'for three months', not 'since three months'. Can you say it once?",
                      "Perfect! How was work?"]
    assert changes == ["for three months", None]          # DRILL section on, then off


def test_only_swaps_and_insertions_are_drilled_never_deletions():
    from backend.call.reminder import drillable
    assert drillable("Since three months", "for three months")             # swap
    assert drillable("two, three friends", "two or three friends")         # insertion
    assert drillable("new design", "the new design")                       # insertion (article)
    assert not drillable("and,", "")                                       # "we say '', not 'and'" (live bug)
    assert not drillable("the best suggestions for them and the best", "the best suggestions for them")
    assert not drillable("very very good", "very good")                    # pure deletion
    assert not drillable("For three months.", "for three months")          # same words: nothing to say
