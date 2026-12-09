# BolEnglish: what is in the code

A map of the repository as of December 2026 (Phase 1 done, Phase 2 in progress): what each part
does, how the parts connect, where data goes, and what is deliberately kept off GitHub.
For setup and commands see the [README](../README.md).

## At a glance

| Area | Folder | Status |
|---|---|---|
| Tutor app (speech → feedback → spoken reply) | `backend/app/`, `web/`, `prototype/` | Working |
| LLM layer (Gemini or local Ollama, JSON output) | `backend/app/llm.py` | Working, retries 503/429 |
| Learner-English **text** dataset from YouTube | `ml/youtube_text/` | Working; 25 Tier B utterances so far |
| Eval **audio** clips from YouTube | `scripts/fetch_yt_clips.py` | Working; 75 clips (61 min) collected locally |
| ASR scoring (WER / CER / speed) | `eval/compute_wer.py` | Ready; needs human-checked transcripts |
| Tests, lint, CI | `tests/`, `pyproject.toml`, `.github/workflows/` | 32 tests, ruff, GitHub Actions |

```mermaid
flowchart LR
  mic[Mic / typed text<br>web/index.html] -->|/api/talk, /api/text| main[main.py<br>FastAPI]
  main --> asr[asr.py<br>faster-whisper<br>+ fluency metrics]
  main --> tutor[tutor.py<br>prompt + TutorReply schema]
  tutor --> llm[llm.py<br>Gemini or Ollama]
  main -->|corrections, natural version,<br>reply| mic
  mic -->|browser speech| tts[Spoken reply]
```

## 1. The tutor app (`backend/app/`, `web/`, `prototype/`)

**`config.py`** reads `.env` with a small built-in loader (`KEY=value`, `export KEY=value`, quotes and
`# comments` are handled; real environment variables win). Settings:

| Variable | Default | Used for |
|---|---|---|
| `GEMINI_API_KEY` | (none) | Gemini access; its presence selects Gemini |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Which Gemini model (`.env` currently pins `gemini-3.6-flash`) |
| `LLM_PROVIDER` | auto | `ollama` to use a local model instead |
| `OLLAMA_MODEL` | `qwen2.5:7b` | Local model name |
| `WHISPER_MODEL` | `small` | Whisper size, or a path to a fine-tuned CTranslate2 model |
| `WHISPER_DEVICE` / `WHISPER_COMPUTE_TYPE` | `cpu` / `int8` | faster-whisper runtime |
| `ASR_LANGUAGE` | `en` | `en` keeps Hinglish in Roman script; empty = auto-detect |

**`asr.py`**: speech to text with faster-whisper.
- `get_model()` loads Whisper once (cached).
- `transcribe(path)` runs Whisper with a *verbatim prompt* ("Umm, so yesterday I go to office…") that
  nudges it to keep mistakes and fillers instead of tidying them, plus voice-activity detection and
  word timestamps.
- `fluency_metrics()` turns word timings into words per minute, long pauses (> 0.7 s) and filler counts
  ("umm", "matlab", "basically", …).

**`llm.py`**: one function, `structured(system, messages, schema)`, that returns a Pydantic object.
- Provider: Gemini if a key is set, or Ollama when `LLM_PROVIDER=ollama`. No Anthropic code.
- `gemini_generate()` retries "high demand" 503s and 429 rate limits with backoff (5, 15, 30, 60 s).
- Errors become `LLMError(message, status)` with plain-language messages (bad key, quota, Ollama not
  running, model not pulled, malformed answer).

**`tutor.py`**: the tutoring brain.
- `SYSTEM_PROMPT` describes a friendly tutor for Hindi speakers and lists typical mistakes ("I am having",
  "since 2 years", missing articles…); explanations are in Roman-script Hinglish.
- `SCENARIOS`: `free_talk`, `job_interview`, `office`, `restaurant`.
- `TutorReply` schema: `corrected_sentence`, `natural_version`, `mistakes[]` (original, corrected, type,
  `explanation_hinglish`) and `reply` (the next conversational turn, ending in a question).
- `get_feedback(history, text, scenario)` is the seam Phase 4 replaces with our own fine-tuned model.

**`main.py`**: FastAPI server.

| Route | What it does |
|---|---|
| `GET /api/health` | `{"ok": true}` |
| `GET /api/scenarios` | Scenario list for the dropdown |
| `POST /api/talk` | Audio upload → Whisper → tutor; returns transcript, feedback, fluency, timings |
| `POST /api/text` | Typed text (or Hinglish, "kaise bolun?") → tutor |
| `/` | Serves `web/` |

Conversations are kept in memory per `session_id` (last 10 turns), so they reset when the server restarts.

**`web/index.html`**: one page, no framework. Hold-to-talk button (MediaRecorder), text box, scenario
picker; shows your sentence with speaking stats, each mistake with its Hinglish explanation, the natural
version and the tutor's reply, which the browser reads aloud (`en-IN` voice).

**`prototype/voice_loop.py`**: the same loop in a terminal: record 6 s from the mic (or pass a file),
print the feedback.

## 2. Learner-English text dataset (`ml/youtube_text/`)

Goal: real sentences from Indian learners (mock interviews, practice calls), with their mistakes kept word
for word, plus a minimal correction and mistake types. Feeds Phase 4 (our own grammar-correction model).

| Step | File | Output (all under `ml/youtube_text/data/`, gitignored) |
|---|---|---|
| Pick sources | `sources.txt` | 11 lines: `category \| channel, playlist or ytsearch \| count` |
| 1a. Captions | `fetch_subs.py` + `vtt_clean.py` | `raw/*.vtt`, `videos.jsonl` (with licence tier) |
| 1b. Or a transcript by Gemini | `gemini_transcribe.py` | `gemini/<id>.json`: word-for-word turns with per-person ids (`learner_1`, `tutor_1`) |
| 2. Label | `label_utterances.py` | `tierA_learner_utterances.jsonl` / `PRIVATE_tierB_learner_utterances.jsonl` |

`label_utterances.py` asks the LLM to keep only learner speech, split it into utterances, add a minimal
correction, mistake types and a caption-noise flag, and give each speaker a key (`video:learner_2`) so
train/test can be split by speaker. Names are removed twice: the prompt asks for `[NAME]`, and
`redact_names()` replaces every name the LLM reports, in code (whole words only; common words such as
"will" are not touched). It is resumable (`labelled_windows.txt`) and has a `--dry-run` cost estimate.

## 3. Eval audio clips (`scripts/fetch_yt_clips.py`)

Collects 30–60 s clips of real Indian-English speech for measuring speech-recognition accuracy.

1. **Licence**: read from YouTube metadata. Tier A = Creative Commons (may be used for training later),
   Tier B = standard licence (evaluation only). `--cc-search` uses YouTube's own Creative Commons filter.
2. **Download**: a low-bitrate audio stream, first 6 minutes only, 4 videos in parallel; a download slower
   than `--download-timeout` (YouTube throttling) is stopped and skipped. Needs ffmpeg, deno and
   `yt-dlp-ejs`.
3. **Cut**: Silero voice detection (bundled with faster-whisper) finds speech; clips are cut inside pauses
   of at least 0.5 s so no word is split; intros, mostly-silent or music-heavy parts are dropped; up to 3
   clips per video, spread across it.
4. **Record**: 16 kHz mono 16-bit WAV in `eval/data/clips/` and a row in `eval/data/manifest.csv`.

`--batch-videos N` runs small test batches; `--dry-run` downloads nothing; a state file in
`eval/data/.cache/` remembers dead-end and repeatedly failing videos.

**Manifest columns**: `clip_id, audio_path, source_url, video_id, speaker_id, duration_sec, license_tier,
reference_text, reference_source`. `reference_source` says how far each transcript can be trusted:

| `reference_source` | Meaning | Scored? |
|---|---|---|
| empty | no transcript yet | no |
| `draft:large-v3-turbo` | machine draft, not yet checked | no (a model graded against its own draft would score ~0%) |
| `human` | checked by ear | **yes** |
| `exclude:<reason>` | wrong language, junk audio | never |

## 4. ASR scoring (`eval/compute_wer.py`)

| Mode | Command | Result |
|---|---|---|
| Baseline | `--models small medium large-v3 large-v3-turbo` | WER, CER, real-time factor, WER per licence tier; per-clip CSV + JSON in `eval/results/`; a Markdown table for the README |
| Drafts | `--models large-v3-turbo --write-drafts` | Fills empty transcripts as `draft:…`, saving after each clip (resumable) |
| Speed only | `--transcribe-only` | Speed + transcripts without touching the manifest |
| Clean-up | `--exclude ID… --reason "…"` / `--restore ID…` | Keep bad clips out, or bring one back as a draft |

It transcribes through `asr.transcribe`, exactly like the app, and measures speed after a warm-up so model
loading isn't counted.

## 5. Quality and safety nets

- **Tests** (`tests/`, 32 cases, no network): `/api/text` with the LLM mocked; label rows keep "my hobbies
  is" word for word and turn names into `[NAME]`; clip planning never cuts a word and respects 30–60 s;
  licence tiers; manifest migration; drafts and excluded clips are never scored. A shared fixture fails any
  test that tries to reach a real LLM and removes API keys from the environment.
- **Lint**: ruff with an explicit rule set (E, F, W, I, B) and a pinned version.
- **CI** (`.github/workflows/ci.yml`): on every push and pull request, fails if any audio, the manifest,
  the dataset folder or `.env` is tracked in git, then runs ruff and pytest. No secrets used.

## 6. What stays on this machine only

| Path | Contents | Why |
|---|---|---|
| `.env` | API key, model settings | secret |
| `eval/data/clips/`, `eval/data/manifest.csv`, `eval/data/.cache/` | audio and transcripts | Tier B licence; voices of real people |
| `ml/youtube_text/data/` | captions, transcripts, labelled utterances | same |
| `eval/results/` | per-clip outputs | derived from the above |

`eval/data/manifest.example.csv` shows the manifest columns without any data.

## 7. Known limits and pinned workarounds

- `av<19`: faster-whisper 1.2.1 calls PyAV with an argument PyAV 19 removed; without the pin no audio
  decodes, in the app or in the eval.
- Gemini models retire: `gemini-2.5-flash` is gone for new keys; set `GEMINI_MODEL` in `.env` when that
  happens again. The newest Flash is sometimes overloaded (503), which is why there are retries.
- YouTube throttles some long videos; the clip fetcher skips them after the timeout.
- Whisper can invent English on non-English or music audio (for example "Thank you so much for
  watching", or a repeated phrase). The eval set marks such clips `exclude` after a listen.
- Sessions live in memory; a restart clears them (database planned for Phase 6).

## 8. Where it goes next

See the README roadmap. In short: finish checking the 75 clip transcripts and record baselines (Phase 2),
fine-tune Whisper on Indian-accented and code-switched speech (3), train a small grammar-correction model
with QLoRA and serve it through Ollama (4), pronunciation scoring (5), real-time streaming voice (6),
deployment and user testing (7).
