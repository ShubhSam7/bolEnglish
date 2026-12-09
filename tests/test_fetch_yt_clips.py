"""Pure helpers of scripts/fetch_yt_clips.py - no network, no audio downloads."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

_spec = importlib.util.spec_from_file_location(
    "fetch_yt_clips", Path(__file__).resolve().parents[1] / "scripts" / "fetch_yt_clips.py")
fyc = importlib.util.module_from_spec(_spec)
sys.modules["fetch_yt_clips"] = fyc
_spec.loader.exec_module(fyc)


def talk(start: float, end: float, utt: float = 4.0, pause: float = 0.8) -> list[tuple[float, float]]:
    """Speech segments of `utt` seconds separated by `pause` seconds."""
    segs, t = [], start
    while t + utt <= end:
        segs.append((t, t + utt))
        t += utt + pause
    return segs


def test_clips_within_bounds_and_cut_inside_pauses():
    segs = talk(0, 600)
    clips = fyc.plan_clips(segs, min_sec=30, max_sec=60, target_sec=45, skip_intro=20)
    assert len(clips) >= 8
    for c in clips:
        assert 30 <= c.duration <= 60
        assert c.start >= 20 - 0.3
        for s, e in segs:   # no speech segment is cut in half
            assert e <= c.start or s >= c.end or (c.start <= s and e <= c.end)


def test_clips_do_not_overlap():
    clips = fyc.plan_clips(talk(0, 400))
    assert all(a.end <= b.start for a, b in zip(clips, clips[1:], strict=False))


def test_no_clip_without_a_clean_pause():
    # one 120 s stretch of continuous speech: no pause to cut at -> nothing usable
    assert fyc.plan_clips([(25.0, 145.0)]) == []


def test_mostly_silence_is_dropped():
    sparse = talk(20, 300, utt=1.0, pause=5.0)     # ~17% speech
    assert fyc.plan_clips(sparse, min_speech_ratio=0.7) == []


@pytest.mark.parametrize("license_, tier", [
    ("Creative Commons Attribution license (reuse allowed)", "A"),
    ("Standard YouTube License", "B"),
    (None, "B"),
])
def test_license_tier(license_, tier):
    assert fyc.license_tier(license_) == tier


def test_spread_picks_evenly():
    assert fyc.spread(list(range(10)), 3) == [0, 4, 9]   # round(4.5) == 4 (banker's rounding)
    assert fyc.spread([1, 2], 5) == [1, 2]


def test_dominant_speaker():
    turns = [{"start": "00:10", "speaker_id": "tutor_1", "text": "Tell me about yourself"},
             {"start": "00:15", "speaker_id": "learner_1", "text": "My name is X and I am fresher from Pune city"},
             {"start": "01:30", "speaker_id": "learner_2", "text": "later"}]
    assert fyc.dominant_speaker(turns, 0, 60) == "learner_1"
    assert fyc.dominant_speaker(turns, 200, 260) is None
    assert fyc.mmss_to_sec("01:02:03") == 3723


def test_write_wav_is_16k_mono_pcm16(tmp_path):
    import wave

    path = tmp_path / "x.wav"
    fyc.write_wav(path, np.zeros(fyc.SR * 2, dtype=np.float32))
    with wave.open(str(path)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) == (16000, 1, 2, 32000)


def test_manifest_round_trip(tmp_path):
    path = tmp_path / "manifest.csv"
    row = dict.fromkeys(fyc.FIELDS, "") | {"clip_id": "abc_0001000", "license_tier": "B"}
    fyc.append_manifest([row], path)
    fyc.append_manifest([row | {"clip_id": "abc_0060000"}], path)
    assert [r["clip_id"] for r in fyc.read_manifest(path)] == ["abc_0001000", "abc_0060000"]


def test_old_manifest_is_migrated_on_append(tmp_path):
    path = tmp_path / "manifest.csv"
    path.write_text(",".join(fyc.OLD_FIELDS) + "\nold_1,a.wav,u,v,s,40,B,hello\n")
    fyc.append_manifest([dict.fromkeys(fyc.FIELDS, "") | {"clip_id": "new_1"}], path)
    assert path.read_text().splitlines()[0].split(",") == fyc.FIELDS
    rows = fyc.read_manifest(path)
    assert [(r["clip_id"], r["reference_text"], r["reference_source"]) for r in rows] == [
        ("old_1", "hello", ""), ("new_1", "", "")]
