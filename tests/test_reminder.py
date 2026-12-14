"""Spoken repeat reminders: wording and the queue -> arm -> take-once logic (no Pipecat needed)."""
from backend.call.reminder import ReminderQueue, reminder_sentence


def test_reminder_sentence_reads_naturally_mid_sentence():
    assert reminder_sentence("Since three months", "For three months.") == \
        "By the way, we say 'for three months', not 'since three months'."
    assert reminder_sentence("I am having two doubts", "I have two questions") == \
        "By the way, we say 'I have two questions', not 'I am having two doubts'."
    assert reminder_sentence("HR told me", "HR told me") .startswith("By the way, we say 'HR")


def test_reminder_waits_for_next_learner_turn_then_is_taken_once():
    q = ReminderQueue()
    assert q.take_for_reply() is None
    q.queue("Since three months", "For three months")
    assert q.take_for_reply() is None          # tutor reply already under way: not this one
    q.on_user_turn_end()
    assert q.take_for_reply() == "By the way, we say 'for three months', not 'since three months'."
    assert q.take_for_reply() is None          # only once
    q.on_user_turn_end()
    assert q.take_for_reply() is None


def test_newer_reminder_replaces_an_unspoken_one():
    q = ReminderQueue()
    q.queue("since two years", "for two years")
    q.queue("he don't", "he doesn't")
    q.on_user_turn_end()
    assert "he doesn't" in q.take_for_reply()
