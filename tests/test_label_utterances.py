"""label_utterances: learner mistakes survive word for word; personal names become [NAME]."""
import label_utterances as lu
import pytest

VIDEO_B = {"video_id": "vid123", "url": "https://www.youtube.com/watch?v=vid123", "category": "job_interview",
           "tier": "B", "license": "Standard YouTube License", "title": "Mock interview"}

VERBATIM = "My hobbies is traveling, my name is Simran Khan and I belong to Jaipur."


def make_window(**kw) -> lu.Window:
    utt = lu.Utterance(timestamp="01:33", speaker_id="learner_2", tutor_prompt="Next we have Simran Khan.",
                       verbatim=VERBATIM,
                       corrected="My hobbies are traveling, my name is Simran Khan and I am from Jaipur.",
                       mistakes=[lu.Mistake(original="hobbies is", corrected="hobbies are",
                                            type="subject_verb_agreement")],
                       is_hinglish=False, caption_noise_suspected=False)
    return lu.Window(learner_utterances=[utt], **kw)


def test_rows_keep_mistakes_and_redact_names():
    [row] = lu.rows_for_window(make_window(names_mentioned=["Simran Khan"]), VIDEO_B, "gemini")

    assert row["verbatim"] == "My hobbies is traveling, my name is [NAME] and I belong to Jaipur."
    assert row["corrected"] == "My hobbies are traveling, my name is [NAME] and I am from Jaipur."
    assert row["tutor_prompt"] == "Next we have [NAME]."
    assert row["mistakes"][0]["original"] == "hobbies is"
    assert row["speaker_key"] == "vid123:learner_2"
    assert row["tier"] == "B" and row["transcript_source"] == "gemini"


def test_verbatim_untouched_when_no_names():
    [row] = lu.rows_for_window(make_window(), VIDEO_B, "captions")
    assert row["verbatim"] == VERBATIM


def test_main_uses_mocked_llm(monkeypatch, tmp_path):
    """End to end through main(): mocked LLM, temporary data dir, Tier B output file only."""
    import json

    data = tmp_path / "data"
    (data / "gemini").mkdir(parents=True)
    (data / "videos.jsonl").write_text(json.dumps(VIDEO_B) + "\n")
    (data / "gemini" / "vid123.json").write_text(json.dumps({"turns": [
        {"start": "01:33", "speaker": "learner", "speaker_id": "learner_2", "text": VERBATIM}]}))
    monkeypatch.setattr(lu, "DATA", data)
    monkeypatch.setattr(lu.llm, "structured",
                        lambda system, messages, schema: make_window(names_mentioned=["Simran Khan"]))
    monkeypatch.setattr("sys.argv", ["label_utterances.py", "--source", "gemini"])

    lu.main()

    rows = [json.loads(line) for line in (data / "PRIVATE_tierB_learner_utterances.jsonl").read_text().splitlines()]
    assert [r["verbatim"] for r in rows] == ["My hobbies is traveling, my name is [NAME] and I belong to Jaipur."]
    assert (data / "tierA_learner_utterances.jsonl").read_text() == ""


@pytest.mark.parametrize("text, names, expected", [
    ("simran khan said hi", ["Simran Khan"], "[NAME] said hi"),                 # full name, any case
    ("Simran said hi", ["Simran Khan"], "[NAME] said hi"),                      # capitalised part
    ("Simranjeet said hi", ["Simran Khan"], "Simranjeet said hi"),              # no substring matches
    ("I will go and Will came", ["Will Smith"], "I will go and [NAME] came"),   # common word survives
    ("Thank you Sushant sir", ["Sushant"], "Thank you [NAME] sir"),
    ("already [NAME] here", ["[NAME]"], "already [NAME] here"),
    ("I go to office yesterday", [], "I go to office yesterday"),
])
def test_redact_names(text, names, expected):
    assert lu.redact_names(text, names) == expected
