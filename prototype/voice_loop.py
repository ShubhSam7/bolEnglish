"""Day 3-4 prototype: the whole app in one terminal script.

    python prototype/voice_loop.py            # record from your mic, 6 s per turn
    python prototype/voice_loop.py clip.wav   # or test with an audio file

Mic recording needs:  pip install sounddevice soundfile
(on Linux also: sudo apt install libportaudio2)
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app import asr, tutor  # noqa: E402

SECONDS = 6
RATE = 16000


def record() -> str:
    import sounddevice as sd
    import soundfile as sf
    input(f"\nPress Enter, then speak for {SECONDS} seconds (Ctrl+C to quit)...")
    audio = sd.rec(int(SECONDS * RATE), samplerate=RATE, channels=1)
    sd.wait()
    path = tempfile.mktemp(suffix=".wav")
    sf.write(path, audio, RATE)
    return path


def show(text: str, fb: tutor.TutorReply, fluency: dict) -> None:
    print(f"\nYou said:  {text}")
    print(f"Fluency:   {fluency['words_per_minute']} wpm, {fluency['pause_count']} pauses, "
          f"{fluency['fillers']} fillers")
    if fb.mistakes:
        for m in fb.mistakes:
            print(f"  ✗ {m.original!r} → {m.corrected!r}  [{m.type}]\n    {m.explanation_hinglish}")
    else:
        print("  ✓ No mistakes!")
    print(f"Natural:   {fb.natural_version}")
    print(f"Tutor:     {fb.reply}")


def main() -> None:
    history: list[dict] = []
    files = sys.argv[1:]
    print("Loading Whisper (first run downloads the model)...")
    asr.get_model()
    while True:
        path = files.pop(0) if files else (None if len(sys.argv) > 1 else record())
        if path is None:
            break
        result = asr.transcribe(path)
        if not result["text"]:
            print("Didn't catch that - try again.")
            continue
        fb = tutor.get_feedback(history, result["text"])
        show(result["text"], fb, result["fluency"])
        history += [{"role": "user", "content": result["text"]},
                    {"role": "assistant", "content": fb.reply}]


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBye! Keep practising 👋")
