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

## Evaluation: ASR baselines (Phase 2)

Audio clips and the filled-in manifest stay **local only**: `eval/data/clips/`,
`eval/data/.cache/` and `eval/data/manifest.csv` are gitignored, and CI fails if any audio
file is committed. `eval/data/manifest.example.csv` shows the columns.

**1. Get 30-60 s clips from YouTube** (needs `brew install ffmpeg deno`):
```bash
python scripts/fetch_yt_clips.py --dry-run --from-sources 3 --target-clips 75   # preview, no downloads
python scripts/fetch_yt_clips.py --from-sources 3 --batch-videos 4                # quick test batch first
python scripts/fetch_yt_clips.py --from-sources 5 --target-clips 75 --download-timeout 90
python scripts/fetch_yt_clips.py --cc-search "mock interview India" --tier A --target-clips 100
```
Clips are cut inside pauses (Silero VAD), saved as 16 kHz mono 16-bit WAV, and tagged
**Tier A** (Creative Commons: may be used for training later) or **Tier B** (standard
licence: evaluation only). Re-running is safe; `--target-clips` counts what's already there.

**2. Write the reference transcripts by ear.** For each row of `eval/data/manifest.csv`, put
exactly what was said in `reference_text`, with mistakes, fillers ("umm", "matlab") and
Hindi words (Roman script) included, and set `reference_source` to `human`.
To start from a machine draft instead of a blank (Whisper large-v3-turbo, about 4x real time
on an M-series CPU):
```bash
python eval/compute_wer.py --models large-v3-turbo --write-drafts    # resumable
```
Drafts are marked `draft:large-v3-turbo` and are **not scored** until you correct them by ear and
set `human`: a model graded against its own draft would score close to 0% WER. Rows without a
checked reference are skipped. `--transcribe-only` reports speed and saves transcripts without
touching the manifest.

Clips that don't belong in an Indian-English eval set (another language, music, junk) can be
left out for good; the text is kept, and `--restore` brings a clip back as a draft:
```bash
python eval/compute_wer.py --exclude CLIP_ID [CLIP_ID ...] --reason "not English"
python eval/compute_wer.py --restore CLIP_ID
```

**3. Run the baseline:**
```bash
python eval/compute_wer.py --models small --limit 5          # quick check
python eval/compute_wer.py --models small medium large-v3    # full baseline
```
This prints WER, CER and real-time factor (RTF: transcription time ÷ audio length, after a
warm-up) for each model, plus WER per licence tier, and a Markdown table ready to paste
below. Per-clip results go to `eval/results/` (gitignored) for error analysis.

### Baselines

| Model | WER | CER | RTF | Clips (min) | Machine |
|---|---|---|---|---|---|
| whisper-small (int8) | _tbd_ | _tbd_ | _tbd_ | _tbd_ | _tbd_ |
| whisper-medium (int8) | _tbd_ | _tbd_ | _tbd_ | _tbd_ | _tbd_ |
| whisper-large-v3 (int8) | _tbd_ | _tbd_ | _tbd_ | _tbd_ | _tbd_ |
| whisper-small fine-tuned (Phase 3) | | | | | |

## Development

```bash
pip install -r requirements-dev.txt
ruff check .
pytest            # no API keys or network needed: the LLM is mocked
```
GitHub Actions runs the same checks on every push and pull request.

## Project layout

```
backend/app/       config.py · asr.py (Whisper + fluency) · llm.py (Gemini/Ollama) · tutor.py · main.py (API)
web/               index.html: single-page UI, no build step
prototype/         voice_loop.py: terminal version of the whole loop
scripts/           fetch_yt_clips.py: 30-60 s eval clips from YouTube, licence-tagged
eval/              compute_wer.py: WER / CER / speed, drafts, exclude
ml/youtube_text/   learner-English text dataset from YouTube (captions or Gemini transcripts)
tests/             pytest suite (no network, LLM mocked)
docs/              ARCHITECTURE.md: what each part does and how they connect
```
Full walkthrough: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Roadmap

- [x] Phase 1: voice loop with pre-trained models
- [ ] Phase 2: eval harness and baselines (WER, grammar correction measured with ERRANT, latency)
- [ ] Phase 3: fine-tune Whisper on Indian-accented and code-switched speech
- [ ] Phase 4: fine-tune a small LLM (QLoRA) for grammar correction and Hinglish→English
- [ ] Phase 5: phoneme-level pronunciation scoring (wav2vec2 + GOP)
- [ ] Phase 6: streaming real-time voice (WebSocket, VAD, streaming TTS)
- [ ] Phase 7: mobile app, deployment, user testing
