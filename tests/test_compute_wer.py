"""compute_wer: machine drafts are never scored unless explicitly allowed."""
import importlib.util
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "compute_wer", Path(__file__).resolve().parents[1] / "eval" / "compute_wer.py")
cw = importlib.util.module_from_spec(_spec)
sys.modules["compute_wer"] = cw
_spec.loader.exec_module(cw)


@pytest.mark.parametrize("row, scorable, with_drafts", [
    ({"reference_text": "", "reference_source": ""}, False, False),
    ({"reference_text": "i go office", "reference_source": "draft:large-v3-turbo"}, False, True),
    ({"reference_text": "i go office", "reference_source": "human"}, True, True),
    ({"reference_text": "i go office"}, True, True),                      # older manifest without the column
])
def test_is_scorable(row, scorable, with_drafts):
    assert cw.is_scorable(row) is scorable
    assert cw.is_scorable(row, include_drafts=True) is with_drafts


def test_normalize_keeps_words_not_formatting():
    assert cw.normalize("Umm, I GO to office’s!") == "umm i go to office's"


def test_excluded_clips_are_never_scored():
    row = {"reference_text": "Ya, kenapa kamu", "reference_source": "exclude:not English"}
    assert not cw.is_scorable(row)
    assert not cw.is_scorable(row, include_drafts=True)


def test_exclude_and_restore_round_trip(tmp_path):
    import csv

    path = tmp_path / "manifest.csv"
    path.write_text("clip_id,audio_path,reference_text,reference_source\n"
                    "a,a.wav,hello there,human\nb,b.wav,junk text,draft:large-v3-turbo\nc,c.wav,,\n")
    assert cw.set_excluded(path, ["b", "c", "zzz"], exclude=True, reason="not English") == ["zzz"]
    rows = {r["clip_id"]: r for r in csv.DictReader(path.open())}
    assert rows["b"]["reference_source"] == "exclude:not English"
    assert rows["b"]["reference_text"] == "junk text"            # text kept
    assert rows["a"]["reference_source"] == "human"              # others untouched

    cw.set_excluded(path, ["b", "c"], exclude=False)
    rows = {r["clip_id"]: r for r in csv.DictReader(path.open())}
    assert rows["b"]["reference_source"] == "draft:restored"     # back, but must be re-checked
    assert rows["c"]["reference_source"] == ""
