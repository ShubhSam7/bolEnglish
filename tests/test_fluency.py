"""Filler and self-correction counting (no Whisper needed: fake word timings)."""
from types import SimpleNamespace as W

from backend.app import asr


def words(spec):
    """spec: [(word, start, end), ...]"""
    return [W(word=w, start=s, end=e) for w, s, e in spec]


def timed(text, step=0.3):
    return words([(w, i * step, i * step + 0.25) for i, w in enumerate(text.split())])


def test_hesitations_always_count():
    assert asr.count_fillers("umm I went uh to the office matlab yesterday") == 3


def test_soft_fillers_only_at_clause_start_or_repeated():
    assert asr.count_fillers("I like cricket and so does my brother") == 0
    assert asr.count_fillers("so I went there, actually it was closed") == 2
    assert asr.count_fillers("it was like like very big") == 1
    assert asr.count_fillers("you know, it was fine") == 1


def test_exact_repeats_are_self_corrections():
    assert asr.count_self_corrections(timed("the the meeting was long")) == 1
    assert asr.count_self_corrections(timed("I go I go to office")) == 1


def test_changed_restart_needs_cutoff_or_pause():
    assert asr.count_self_corrections(timed("I think I can do it")) == 0
    assert asr.count_self_corrections(timed("I go- I went to office")) == 1
    paused = words([("I", 0, .2), ("go", .3, .5), ("I", 1.0, 1.2), ("went", 1.3, 1.5)])
    assert asr.count_self_corrections(paused) == 1


def test_fluency_metrics_includes_new_fields():
    seg = W(words=timed("umm I go- I went to the office"))
    m = asr.fluency_metrics([seg], "umm I go- I went to the office")
    assert m["fillers"] == 1 and m["self_corrections"] == 1 and m["pause_count"] == 0
    assert asr.fluency_metrics([], "")["self_corrections"] == 0
