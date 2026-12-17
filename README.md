# BolEnglish 🎤

An AI spoken-English coach for Hindi / Hinglish speakers. Speak (or type Hinglish),
get your mistakes corrected with explanations in simple Hinglish, and keep the
conversation going in practice scenarios (job interview, office, restaurant…).

**Status:** a real-time practice call built from two loops, with accounts, 30-day memory and a progress
page, plus the original text / hold-to-talk page.
Later phases replace the hosted models with our own fine-tuned ones (see Roadmap).

**Build notes:** [what's built, the tech stack, caveats and next features](https://claude.ai/artifact/9o1afaY3o7ygEhA1HGuJAM)
(handwritten-style page, 17 Dec 2026).

```
FAST LOOP (the call, ~1-1.5 s)
  mic ─► WebRTC ─► Sarvam streaming STT ─► end-of-turn (Silero VAD + smart-turn)
      ─► Groq gpt-oss-120b, or Gemini Flash-Lite (streamed, 1-2 sentences, at most one gentle recast)
      ─► Sarvam TTS ─► speaker
SLOW LOOP (background, a few seconds, never delays the call)
  turn audio ─► ElevenLabs Scribe, or local Whisper (verbatim + word timings) ─► fluency metrics
             └► feedback JSON (Groq or Gemini: ranked mistakes, Hinglish explanations)
                 ─► saved to Neon ─► a mistake repeated in the call: the bot says
                    "By the way, we say 'X', not 'Y'." before its next reply
MEMORY: the tutor starts each call knowing your last 30 days (recurring mistakes, trends);
        /progress shows the same.
```

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add GEMINI_API_KEY (free at aistudio.google.com)
```
You need `ffmpeg` installed (`sudo apt install ffmpeg` / `brew install ffmpeg`).
Feedback transcription uses ElevenLabs Scribe when `ELEVENLABS_API_KEY` is set (no model download). Without
it, or when a Scribe request fails, local Whisper is used; its first run downloads the model (~460 MB for `small`).

### Accounts and memory (Neon + Better Auth)

Calls need a signed-in user. Users, sessions and the 30-day learner memory live in one Neon Postgres database.

1. Create a Neon project and put its connection string in `.env` as `DATABASE_URL`.
2. Set `BETTER_AUTH_SECRET` (e.g. `openssl rand -base64 32`) and `BETTER_AUTH_URL=http://localhost:3000`.
3. Let the Next.js app read the same `.env`: Next only loads env files from `frontend/`, so link it once:
   `ln -s ../.env frontend/.env.local`
4. Create the tables: Better Auth's own (`"user"`, `session`, `account`, `verification`) with its CLI
   (`cd frontend && npx @better-auth/cli migrate`), then the app's with `python -m backend.app.db migrate`
   (`calls`, `turns`, `mistakes`; safe to re-run).

Rows older than 30 days are deleted when the learner starts a call. Postgres may log an `sslmode` warning; it is
harmless, and `sslmode=verify-full` in `DATABASE_URL` silences it.

**Better Auth dashboard (optional):** set `BETTER_AUTH_API_KEY` from dash.better-auth.com, run `ngrok http 3000`,
and add the tunnel's https address to `BETTER_AUTH_TRUSTED_ORIGINS` (comma-separated). The dashboard works only
while the tunnel runs; a new ngrok address means updating that variable and restarting `npm run dev`.

### Free LLM options
| Option | Setup | Good for |
|---|---|---|
| **Groq** (default when set) | `GROQ_API_KEY=...` in `.env` | Fastest replies (~0.5 s); free tier is 200k tokens/day, which a long test session can use up |
| **Gemini** | `GEMINI_API_KEY=...` in `.env` | Free tier has daily request limits; used when there is no Groq key |
| **Ollama** (local) | Install from ollama.com, `ollama pull qwen2.5:7b`, set `LLM_PROVIDER=ollama` | Unlimited and offline; slower and less accurate. Needs about 8 GB RAM |

## Run

**Web app** (two terminals; Node 20+):
```bash
# terminal 1: API on :8000 (add --reload while developing so code changes are picked up)
uvicorn backend.app.main:app --reload

# terminal 2: Next.js UI on :3000 (proxies /api/* to :8000)
cd frontend && npm install && npm run dev
```
Open http://localhost:3000, sign up, and start the real-time practice call (needs `SARVAM_API_KEY` and
`GROQ_API_KEY`, or `GEMINI_API_KEY` with `CALL_LLM_PROVIDER=gemini`). http://localhost:3000/progress shows your
recurring mistakes and per-call trends; http://localhost:3000/text is the text / hold-to-talk mode. Shortcuts on the call page: `Space` mute, `C` captions. If FastAPI runs somewhere
else, start the UI with `BACKEND_URL=http://host:port npm run dev`.

Call settings (`.env`): `SARVAM_STT_MODE` (default `verbatim`, keeps mistakes), `SARVAM_TTS_VOICE`,
`TURN_STOP_SECS` (longest thinking pause before the turn ends, default 3 s), `GROQ_MODEL`
(default `openai/gpt-oss-120b`), `KEEP_CALL_AUDIO` (save learner turns to `data/calls/`, only with consent).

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
backend/app/       config.py · asr.py (Scribe/Whisper + fluency) · llm.py (Groq/Gemini/Ollama) · tutor.py · main.py (API)
                   auth.py (checks the Better Auth cookie) · db.py · store.py (30-day memory) · patterns.py
backend/call/      bot.py (Pipecat call pipeline) · session.py (background feedback) · reminder.py (spoken
                   repeat reminder) · server.py (WebRTC offer)
backend/db/        schema.sql: calls, turns, mistakes (Neon)
frontend/          Next.js (App Router, TS, Tailwind, Better Auth): / = call, /login, /progress, /text
prototype/         voice_loop.py: terminal version of the whole loop
scripts/           fetch_yt_clips.py: 30-60 s eval clips from YouTube, licence-tagged
eval/              compute_wer.py: WER / CER / speed, drafts, exclude
ml/youtube_text/   learner-English text dataset from YouTube (captions or Gemini transcripts)
tests/             pytest suite (no network, LLM mocked)
docs/              ARCHITECTURE.md: what each part does and how they connect
```
Full walkthrough: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Hosting it for others (HTTPS, UDP, TURN, Docker):
[docs/DEPLOY.md](docs/DEPLOY.md).

## Roadmap

- [x] Phase 1: voice loop with pre-trained models
- [x] Step 1: real-time call (Pipecat + Sarvam + Gemini) with background feedback cards
- [x] Step 2a: after-call summary, accounts (Better Auth), 30-day mistake memory in Neon, /progress, spoken
      repeat reminder
- [x] Step 2b: per-turn latency p50/p95 (`calls.latency`), "say it again" drill, "Stuck?" hint for beginners
- [ ] Step 3: STT comparison on learner clips (Whisper vs Sarvam vs ElevenLabs): WER + "mistakes kept";
      needs the 71 draft transcripts checked by ear first
- [ ] Step 4: pronunciation (Azure Pronunciation Assessment first; intelligibility, not accent)
- [ ] Phase 3: fine-tune Whisper on Indian-accented and code-switched speech
- [ ] Phase 4: fine-tune a small LLM (QLoRA) for grammar feedback (replaces `tutor.analyze_turn`)
- [ ] Phase 5: own phoneme-level pronunciation scoring (wav2vec2 + GOP, L2-ARCTIC / speechocean762)
- [ ] Phase 7: mobile app, deployment, user testing
