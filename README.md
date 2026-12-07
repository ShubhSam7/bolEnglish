# BolEnglish 🎤

An AI spoken-English coach for Hindi / Hinglish speakers. Speak (or type Hinglish),
get your mistakes corrected with explanations in simple Hinglish, and keep the
conversation going in practice scenarios (job interview, office, restaurant…).

**Status: Phase 1 MVP.** Pre-trained Whisper for speech-to-text plus an LLM for
feedback. Later phases replace these with fine-tuned models (see Roadmap).

```
Browser (record / type) ──► FastAPI ──► faster-whisper (ASR + fluency metrics)
        ▲                       └─────► Tutor LLM (structured JSON feedback)
        └── corrections + reply + browser TTS
```

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add GEMINI_API_KEY (free at aistudio.google.com)
```
You need `ffmpeg` installed (`sudo apt install ffmpeg` / `brew install ffmpeg`).
The first run downloads the Whisper model (~460 MB for `small`).

### Free LLM options
| Option | Setup | Good for |
|---|---|---|
| **Gemini** (default) | `GEMINI_API_KEY=...` in `.env` | Best quality; free tier has daily request limits |
| **Ollama** (local) | Install from ollama.com, `ollama pull qwen2.5:7b`, set `LLM_PROVIDER=ollama` | Unlimited and offline; slower and less accurate. Needs about 8 GB RAM |

## Run

**Web app:**
```bash
uvicorn backend.app.main:app --reload
# open http://localhost:8000. Hold the mic button to talk, or type.
```

**Terminal prototype** (the Day 3-4 script):
```bash
pip install sounddevice soundfile      # Linux: sudo apt install libportaudio2
python prototype/voice_loop.py          # mic
python prototype/voice_loop.py my.wav   # or a file
```

## Evaluation (do this in week 1!)

1. Record 50-100 short clips of real Indian-English / Hinglish speech into `eval/data/audio/`.
2. Add one row per clip to `eval/data/manifest.csv` with the **verbatim** transcript
   (mistakes and "umm"s included) and the corrected sentence.
3. `python eval/compute_wer.py` prints the baseline WER/CER and saves a JSON report in `eval/results/`.

| Model | WER | CER | Notes |
|---|---|---|---|
| whisper-small (baseline) | _fill in_ | _fill in_ | |
| whisper-small fine-tuned (Phase 3) | | | |

## Project layout

```
backend/app/   config.py · asr.py (Whisper + fluency) · tutor.py (LLM feedback) · main.py (API)
web/           index.html: single-page UI, no build step
prototype/     voice_loop.py: terminal version of the whole loop
eval/          compute_wer.py + your test set
ml/            training notebooks (Phase 3+)
```

## Roadmap

- [x] Phase 1: voice loop with pre-trained models
- [ ] Phase 2: eval harness and baselines (WER, grammar correction measured with ERRANT, latency)
- [ ] Phase 3: fine-tune Whisper on Indian-accented and code-switched speech
- [ ] Phase 4: fine-tune a small LLM (QLoRA) for grammar correction and Hinglish→English
- [ ] Phase 5: phoneme-level pronunciation scoring (wav2vec2 + GOP)
- [ ] Phase 6: streaming real-time voice (WebSocket, VAD, streaming TTS)
- [ ] Phase 7: mobile app, deployment, user testing
