# BolEnglish: what is in the code

A map of the repository as of December 2026 (Phase 1 and the real-time call done; STT eval in progress): what each part
does, how the parts connect, where data goes, and what is deliberately kept off GitHub.
For setup and commands see the [README](../README.md).

## At a glance

| Area | Folder | Status |
|---|---|---|
| Real-time call: fast reply loop + background feedback | `backend/call/`, `frontend/` (route `/`) | Working; needs Sarvam + Groq keys |
| Accounts + 30-day learner memory + progress page | `backend/app/{auth,db,store,patterns}.py`, `backend/db/`, `frontend/` (`/login`, `/progress`) | Working; needs Neon (`DATABASE_URL`) + `BETTER_AUTH_SECRET` |
| Tutor app, text / hold-to-talk (speech → feedback → spoken reply) | `backend/app/`, `frontend/` (route `/text`), `prototype/` | Working |
| LLM layer (Groq, Gemini or local Ollama, JSON output) | `backend/app/llm.py` | Working, retries 503/429 |
| Learner-English **text** dataset from YouTube | `ml/youtube_text/` | Working; 25 Tier B utterances so far |
| Eval **audio** clips from YouTube | `scripts/fetch_yt_clips.py` | Working; 75 clips (61 min) collected locally |
| ASR scoring (WER / CER / speed) | `eval/compute_wer.py` | Ready; needs human-checked transcripts |
| Tests, lint, CI | `tests/`, `pyproject.toml`, `.github/workflows/` | 105 tests, ruff, GitHub Actions |

```mermaid
flowchart LR
  mic[Mic / typed text<br>frontend /text] -->|/api/talk, /api/text| main[main.py<br>FastAPI]
  main --> asr[asr.py<br>ElevenLabs Scribe or faster-whisper<br>+ fluency metrics]
  main --> tutor[tutor.py<br>prompt + TutorReply schema]
  tutor --> llm[llm.py<br>Gemini or Ollama]
  main -->|corrections, natural version,<br>reply| mic
  mic -->|browser speech| tts[Spoken reply]
```

## 1. The tutor app (`backend/app/`, `frontend/`, `prototype/`)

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

**`asr.py`**: speech to text for learner turns.
- `transcribe(path)` uses **ElevenLabs Scribe** (`scribe_v3`, verbatim by default, word timings, ~1.5 s) when
  `ELEVENLABS_API_KEY` is set (`FEEDBACK_STT=auto|scribe|whisper`). Any Scribe failure (bad key, quota,
  timeout) falls back to Whisper for that turn, warned once. `parse_scribe` keeps only `type == "word"` items.
- `get_model()` loads Whisper once (cached), importing faster-whisper only then, so a Scribe-only server never
  loads it.
- `transcribe_whisper(path)` runs Whisper with a *verbatim prompt* ("Umm, so yesterday I go to office…") that
  nudges it to keep mistakes and fillers instead of tidying them, plus voice-activity detection and
  word timestamps.
- `fluency_from_words()` (fed by Scribe words or, via `fluency_metrics()`, Whisper segments) turns word timings into words per minute, long pauses (> 0.7 s), fillers and
  self-corrections. Hesitations ("umm", "matlab") always count; real words used as fillers ("so",
  "like", "actually") only at the start of a clause or when doubled. A self-correction is an exact
  repeat ("the the") or a restart after a cut-off or pause ("I go- I went"), so "I think I can" is not one.

**`llm.py`**: one function, `structured(system, messages, schema)`, that returns a Pydantic object.
- Provider: Gemini if a key is set, or Ollama when `LLM_PROVIDER=ollama`. No Anthropic code.
- `gemini_generate()` retries "high demand" 503s and 429 rate limits with backoff (5, 15, 30, 60 s).
- Errors become `LLMError(message, status)` with plain-language messages (bad key, quota, Ollama not
  running, model not pulled, malformed answer).

**`tutor.py`**: the tutoring brain, split for the two loops.
- `reply_prompt(scenario, level, practice)`: system prompt for the **fast loop**. 1-2 spoken sentences,
  at most one *recast* ("Oh, you *went* to the office?"), never explains grammar, Hindi lifeline,
  adapts to beginner / intermediate / advanced, and can weave in the learner's recurring mistakes.
- `analyze_turn(history, text, scenario) -> TurnFeedback`: the **slow loop** and the Phase 4 seam.
  Mistakes carry `impact` (high = could be misunderstood) and come back ranked; cards show the top
  `CARD_LIMIT` (2), the report shows all.
- `SYSTEM_PROMPT` describes a friendly tutor for Hindi speakers and lists typical mistakes ("I am having",
  "since 2 years", missing articles…); explanations are in Roman-script Hinglish.
- `SCENARIOS`: `free_talk`, `job_interview`, `office`, `restaurant`.
- `TutorReply` schema: `corrected_sentence`, `natural_version`, `mistakes[]` (original, corrected, type,
  `explanation_hinglish`) and `reply` (the next conversational turn, ending in a question).
- `get_feedback(history, text, scenario)`: the original one-call version (feedback + reply), still used
  by the text page and the terminal prototype.

**`main.py`**: FastAPI server.

| Route | What it does |
|---|---|
| `GET /api/health` | `{"ok": true}` |
| `GET /api/scenarios` | Scenario list for the dropdown |
| `POST /api/talk` | Audio upload → Whisper → tutor; returns transcript, feedback, fluency, timings |
| `POST /api/text` | Typed text (or Hinglish, "kaise bolun?") → tutor |
| `POST/PATCH /api/offer` | WebRTC signalling for the call (see 1b); 401 without a valid session |
| `GET /api/ice` | STUN/TURN servers for the browser's `RTCPeerConnection`, from env (signed-in users only) |
| `GET /api/progress?tz=` | The signed-in learner's last 30 days: patterns with trends, per-call stats, `streak_days`, `today_minutes`, `active_days_7d`, `recent_calls` with scores (see 1c, 1d) |
| `GET/PUT /api/profile` | Onboarding choices: 3-5 topics, level, daily goal; `onboarded_at` set on the first save |
| `GET /api/calls/{id}/report` | Post-call scorecard for one of the learner's own calls (404 otherwise) |

Conversations are kept in memory per `session_id` (last 10 turns), so they reset when the server restarts.

**`frontend/`** (Next.js 16 App Router, TypeScript, Tailwind v4): the UI. The backend is API-only; in dev,
`next.config.ts` proxies `/api/*` to FastAPI (CORS also allows `localhost:3000`).
- `src/types/bolenglish.ts`: every backend contract (REST bodies, `/api/offer`, RTVI data-channel messages,
  feedback card and summary shapes), written from the Python code.
- `src/hooks/useCallSession.ts`: a plain `RTCPeerConnection` (mic with echo cancellation, non-trickle ICE,
  `POST /api/offer`), a `chat` data channel speaking RTVI (sends `client-ready`, `end_call`), tutor audio
  playback, Web Audio analysers for mic and tutor levels, turn state, captions, cards, summary, `Space`/`C` keys.
  Tutor captions come from RTVI `bot-tts-text` (what is actually spoken). `bot-transcription` carries only LLM
  text and would miss the spoken repeat reminder.
- `src/lib/auth.ts` + `src/app/api/auth/[...all]`: Better Auth (see 1c). `src/proxy.ts` sends signed-out
  visitors on `/`, `/text`, `/progress` to `/login`.
- `StuckHint` (route `/`): after 7 s of silence on the learner's turn, a pill "Stuck? Just ask: 'Isko English
  mein kya bolte hain?'" (click for two more examples; dismissible for good).
- Route `/login`: sign up / sign in. Route `/progress`: recurring mistakes with trend badges (new this week,
  still frequent, fewer this week, improving) and small per-call charts.
- Route `/`: `AcousticOrb` (canvas ring driven by real audio levels), `CallDock`, `LiveCaptions` (optional,
  fixed height), `SessionControls` (scenario, level), `FeedbackSidebar` (collapsed to a telemetry rail during
  the call; opens with the after-call summary).
- Route `/text`: text and hold-to-talk turns on `/api/text` and `/api/talk`, browser speech for the reply.

**`prototype/voice_loop.py`**: the same loop in a terminal: record 6 s from the mic (or pass a file),
print the feedback.

## 1b. The real-time call (`backend/call/`, `frontend/` route `/`)

Two loops, so detailed feedback never slows the conversation:

| | Fast loop (the call) | Slow loop (feedback) |
|---|---|---|
| Runs | in the Pipecat pipeline | an `asyncio` task per learner turn |
| Steps | WebRTC in → ElevenLabs realtime STT (`scribe_v2_realtime`; Sarvam with `CALL_STT=sarvam`) → end-of-turn → Groq gpt-oss-120b or Gemini Flash-Lite (streamed, `reply_prompt`) → reminder speaker → ElevenLabs Flash v2.5 TTS in the chosen tutor's voice (Sarvam with `CALL_TTS=sarvam`) → WebRTC out | turn audio → Whisper (`asr.transcribe`: verbatim + word timings + fluency) → `tutor.analyze_turn` → `feedback_card` to the browser |
| Target | ~1-1.5 s to the first spoken word | a few seconds |

- **`bot.py`**: builds the pipeline `transport.input → AudioTap → STT → user aggregator → LLM →
  ReplyGuard → ReminderSpeaker → TTS → transport.output → assistant aggregator`. For a signed-in learner it first loads
  the last 30 days (`store.learner_history`) into the reply prompt (name, LEARNER HISTORY, practice targets) and
  creates the `calls` row. After every feedback card the reply model's system prompt is refreshed with
  MISTAKES SO FAR, so it can answer "what mistakes have I made?", and the card is saved to Neon in the background. End-of-turn is Silero VAD (`VAD_STOP_SECS`) plus the local
  smart-turn v3 model, with `TURN_STOP_SECS` (3 s) as the longest thinking pause allowed. Sarvam runs with
  `endpointing="manual"` so our patient turn detection decides, not Sarvam's. Barge-in is on.
  `AudioTap` copies input audio into a 90 s ring buffer; on `on_user_turn_stopped` the turn is cut out
  (with 0.6 s pre-roll) and handed to the session. On connect the bot greets first.
- **`session.py`** (`CallSession`, no Pipecat imports, unit-tested): conversation history, background
  feedback, and the cards kept for the report. Whisper runs one turn at a time (CPU bound); turn audio is
  a temp file unless `KEEP_CALL_AUDIO` is on. Errors become a `feedback_error` card and never stop the call.
- **`latency.py`**: Pipecat's `UserBotLatencyObserver` reports each learner turn (silence → tutor's first sound,
  with end-of-turn wait and STT/LLM/TTS first-byte times); per-turn records plus p50/p95 go to `calls.latency`
  (jsonb) when the call ends. `.claude/research/scripts/latency_report.py` prints p50/p95 over recent calls.
- **Drill ("say it again")**: the repeat reminder ends with "Can you say it once?"; the model's own reply in that
  turn is not spoken, and the next reply gets a one-time DRILL section (`tutor.drill_section`): praise briefly if
  they said it, else model it once more, then carry on.
- **`reminder.py`**: the spoken repeat reminder. When `CallSession` sees a mistake pattern for the 2nd time
  (fuzzy match on the model's `rule` name, `patterns.same_pattern`), `ReminderQueue` holds one sentence
  ("By the way, we say 'for three months', not 'since three months'."). It is armed when the learner's next turn
  ends, and `ReminderSpeaker` pushes it as a `TTSSpeakFrame` right before that reply. The bot says it itself
  because the LLM ignored the same request in its prompt (research log R10). Once per pattern per call.
- **Reply-model safety:** `make_reply_llms` puts the configured model first and the other one (if its key is set) behind it in an `LLMSwitcher`; `FailoverOn429` switches for the rest of the call when the active one is rate limited and re-runs that turn once. `reply_guard.py` (`ReplyGuard`, between LLM and reminder speaker) drops replies that read like the model's reasoning and asks the learner to repeat after an empty reply. `trim_messages` keeps the reply context to the last 16 messages (R12).
- **`server.py`**: `POST/PATCH /api/offer` (WebRTC signalling via Pipecat's `SmallWebRTCRequestHandler`),
  mounted on the main app; Pipecat is imported lazily so tests and the text page don't load it.
- **Browser side**: `frontend/src/hooks/useCallSession.ts` (see section 1).

Why transcribe again in the slow loop: Sarvam's streaming transcript drives the conversation, but it drops
mistake words ("Since three months" → "Three months", R8). Feedback needs a transcript that keeps mistakes plus
word timings for fluency; `asr.transcribe` (Scribe, Whisper as fallback) gives both.

## 1c. Accounts and memory (`backend/app/auth.py`, `db.py`, `store.py`, `patterns.py`, `backend/db/`)

- **Sign-in** is Better Auth in the Next.js app (`frontend/src/lib/auth.ts`, email + password, 30-day sessions).
  Its tables (`"user"`, `session`, `account`, `verification`) live in Neon.
- **`auth.py`**: FastAPI checks the same cookie on its own: the HMAC-SHA256 signature with `BETTER_AUTH_SECRET`
  first (a forged cookie never reaches the database), then a live row in `session`.
- **`db.py`**: short-lived psycopg connections to `DATABASE_URL`; `python -m backend.app.db migrate` applies
  `backend/db/schema.sql` (`calls`, `turns`, `mistakes`, all cascading from `"user"`).
- **`store.py`**: writes (`create_call`, `save_card` per feedback card, `finish_call` with the summary,
  `purge_old` = 30-day retention) and reads: `learner_history()` for the tutor at call start, `progress()` for
  `/progress`. `summarise_mistakes` groups rows into patterns with a trend: `new` (only this week), `improving`
  (seen before this week, not this week), `still_frequent`, `steady`. The tutor may only describe a pattern as
  improved when it is marked `improving` (`tutor.history_section` says so explicitly).
- **`patterns.py`**: when two mistakes are "the same pattern" (same type and a matching rule name, by word subset
  or Jaccard ≥ 0.6), shared by the call and the 30-day history.
- **Env:** `frontend/.env.local` is a symlink to the root `.env`, so Next.js and FastAPI read the same
  `DATABASE_URL` and `BETTER_AUTH_SECRET` (Next.js loads env files only from `frontend/`).
- **Dashboard (optional):** `BETTER_AUTH_API_KEY` turns on Better Auth's hosted dashboard. It reaches the app
  only through `ngrok http 3000`, with the tunnel address in `BETTER_AUTH_TRUSTED_ORIGINS`.

## 1d. Practice studio (UI phases 1-4)

- **Design system** (`frontend/src/app/globals.css`, `lib/theme.ts`, `components/ThemeProvider.tsx`): five themes on
  `<html data-theme>` (Obsidian Titanium default, Midnight Slate, Swiss Cobalt, Matcha & Oat, Warm Paper), saved in
  `localStorage` and applied by an inline `<head>` script before paint. Fonts: Instrument Serif, Plus Jakarta Sans,
  JetBrains Mono. `AppShell`: full-height 228 px left rail (no top bar), bottom tabs on phones; locked during a call.
- **Tutors** (`backend/app/tutors.py`, `frontend/src/lib/tutors.ts`, `components/TutorAvatar.tsx`): Avani, Alice, Chris, George, each an ElevenLabs voice plus a name and style in the prompt; chosen on `/call` before the call (saved in localStorage) and drawn as an illustrated portrait inside the voice ring, its mouth following the tutor's audio. Feedback is shown only after the call (no in-call notes). Text Mode was removed from the UI (`/api/text` and `/api/talk` remain for the prototype and tests).
- **Routes:** `/` is public (landing for visitors; `/onboarding` until the profile is saved; then the Practice Hub),
  `/onboarding`, `/call?mode=free|sprint|mission&scenario=&level=&topic=&prompt=`, `/report/[callId]`, `/progress`,
  `/login`. `src/proxy.ts` guards every route except `/` and `/login`.
- **Practice Hub** (`components/PracticeHub.tsx`, content in `lib/practice.ts`): streak + daily goal, Free Talk on the
  learner's topics, 60-second sprint prompts, three micro-lessons from recurring mistakes (starters for new learners),
  three roleplay missions (same keys and objectives as `tutor.MISSIONS`), recent calls.
- **Call options:** `tutor.normalize_call_options` checks the browser's `requestData` (mode, scenario, level, topic,
  sprint prompt) and adds the saved topics; `tutor.mode_section` adds TOPICS / SPRINT MODE / MISSION to the reply
  prompt; the greeting depends on the mode. Natural Flow: the tutor only checks a phrase when meaning is unclear and
  never repeats the learner's whole sentence; everything else is logged silently (the call's "N notes logged" drawer).
- **Scorecard** (`backend/app/scorecard.py`, `components/ReportView.tsx`): deterministic 0-100 grammar, fluency,
  clarity, vocabulary and overall from the stored turns and mistakes (formulas in the module docstring); the
  transcript underlines each logged phrase, and the Hinglish inspector shows what to say instead and why. The call's
  summary and `call_started` carry `call_id`, so ending a call opens `/report/<id>`. Tutor replies are saved per turn
  (`turns.tutor_reply`); `user_profiles` holds the onboarding choices and is kept beyond the 30-day window.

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
- Sessions live in memory; a restart clears them (SQLite store planned for Step 2).
- Pipecat is pinned (1.18.0): its API changes between minor versions. Some Gemini models reject
  `thinking_level=minimal`, so the call defaults to `low`.

## 8. Where it goes next

See the README roadmap. In short: after-call report, mistake profile and latency logging (Step 2); check the
71 clip transcripts by ear and compare Whisper, Sarvam and ElevenLabs on them (Step 3); pronunciation with
Azure, then our own wav2vec2 scorer (Step 4 / Phase 5); then swap in fine-tuned Whisper (Phase 3) and a
fine-tuned grammar model (Phase 4) behind the same seams.
