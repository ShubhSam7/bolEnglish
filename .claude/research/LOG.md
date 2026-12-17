# BolEnglish research and test log

Every experiment, comparison and decision, with the numbers behind it. Newest entries at the bottom
of each section; each one gives the **question, setup, result, decision**. Scripts to reproduce are in
`.claude/research/scripts/`.

Machine for all runs unless noted: Apple M1 Pro, 32 GB, macOS, Python 3.14, Pipecat 1.18.0.

---

## R1 · 2026-12-10 · Gap check: existing code vs the "two loops" plan

**Question:** how much of the target design (fast conversation loop + slow feedback loop) did the
Phase 1 code already cover?

**Method:** read every module (`backend/app/*`, `web/index.html`, `eval/compute_wer.py`, manifest).

**Result:**

| Plan item | Before | Gap |
|---|---|---|
| Grammar/vocab JSON feedback, Hinglish explanations | ✅ `tutor.py` | reply and feedback were **one** LLM call, so the learner waited for the full analysis |
| Fluency from word timings | ✅ partly | "so/like/actually" always counted as fillers; no self-corrections |
| Real-time call (WebRTC, VAD, end-of-turn, barge-in) | ❌ hold-to-talk upload | whole pipeline missing |
| Streaming STT / TTS | ❌ batch Whisper, browser `speechSynthesis` | |
| Recast-style reply, ≤ 1–2 corrections, ranked | ❌ "list each mistake", all shown | no impact field |
| Cards during call, after-call report | ❌ | |
| Pronunciation, mistake profile, latency p50/p95 | ❌ | |
| STT comparison | ⚠️ harness is Whisper-only; 71 clips `draft`, **0 `human`**, so nothing is scorable | |

**Decision:** keep `tutor.py`/`asr.py`/`llm.py` as the slow loop; build the fast loop with Pipecat;
order of work = plan's build order (call → cards/report → STT comparison → pronunciation → own models).

---

## R2 · 2026-12-10 · Fluency heuristics: avoiding false positives

**Question:** do the filler and self-correction counters penalise normal speech?

**Cases tested** (`tests/test_fluency.py`):

| Input | Old count | New count | Why |
|---|---|---|---|
| "I like cricket and so does my brother" | 2 fillers | **0** | "like"/"so" are real words here |
| "so I went there, actually it was closed" | 2 | 2 | clause-initial = filler use |
| "it was like like very big" | 2 | 1 | doubled = one hesitation |
| "I go- I went to office" | — | 1 self-correction | cut-off restart |
| "I think I can do it" | (first draft counted 1) | **0** | changed restart only counts after a cut-off or ≥ 0.3 s pause |

**Decision:** hesitation sounds (umm, uh, matlab, yaar) always count; soft fillers only clause-initially or
doubled; self-correction = exact repeat, or a 2-word restart with a cut-off/pause. My first self-correction
rule flagged "I think I can"; the pause/cut-off condition was added because of that case.

---

## R3 · 2026-12-10 · Framework and providers for the call

**Decision by the user:** Pipecat (pure Python, local SmallWebRTC transport, no media server) and
Sarvam for STT + TTS (built for Indian speech, Indian-English voices).

**API facts verified in the installed code (not from memory):**
- `SarvamRealtimeSTTService` supports `mode="verbatim"` (keeps fillers and mistakes) and
  `endpointing="manual"` (our own patient end-of-turn decides, not Sarvam's server VAD).
- Pipecat's default end-of-turn = Silero VAD + local smart-turn v3 ONNX model; we raised the max silence
  (`TURN_STOP_SECS`) to 3 s because learners pause to think.
- `AudioBufferProcessor.on_user_turn_audio` only fires after the **bot's** turn ends (turn tracker), which
  would delay feedback by a whole reply, so we use our own ring buffer + `on_user_turn_stopped` instead.
- Browser client: `@pipecat-ai/client-js@1.19.0` + `small-webrtc-transport@1.12.0` (checked on npm);
  the transport sends `requestData` in camelCase, so the server parses it with `SmallWebRTCRequest.from_dict`.

---

## R4 · 2026-12-10 · Reply LLM: Gemini options

**Question:** which LLM gives the fastest *good* short reply with a recast?

**Setup:** same system prompt (`tutor.reply_prompt("office","intermediate")`), learner turn
"Yesterday/Today I go to office and um the meeting was very much long. Since two years I am working there.",
streamed, `thinking_level=low`, time to first token. Script: `bench_reply_llm.py gemini …`.

| Model | First token | Output | Notes |
|---|---|---|---|
| gemini-3.8-flash (`.env` default) | — | 503 "high demand" ×2 probes | also rejects `thinking_level=minimal` (400) |
| gemini-3.7-flash | — | 503 ×4 | |
| gemini-3.6-flash | 3.24 / 3.52 / 3.61 s | **broken**: "Max", "Scenario context:", "Oh, you went to" | thinking eats the 150-token budget |
| gemini-3.1-flash-lite | — | 503 | |
| **gemini-3.5-flash-lite** | **0.47 / 0.50 / 0.57 s** | good recasts: "Oh, you went to the office and the meeting was very long?" | only Gemini model up and fast |

**Decision:** if Gemini is used for the call, use `gemini-3.5-flash-lite` (`GEMINI_CALL_MODEL`). Feedback
calls switch to a fallback model straight after a 503 (`GEMINI_FALLBACK_MODEL`) instead of 5+15+30 s waits.

---

## R5 · 2026-12-10 · Reply LLM: Groq vs Gemini vs Ollama

**Ollama:** not installed on this machine, so **not measured**. On an M1 Pro a 7B model would run, but
quality for recasts and Hinglish is expected to be well below 70B+-class hosted models; skipped.

**Groq models available to the key:** gpt-oss-120b, gpt-oss-20b, gpt-oss-safeguard-20b,
qwen/qwen3.8-27b, allam-2-7b, plus Whisper and Orpheus TTS models.

**Two rounds, same setup as R4** (`bench_reply_llm.py groq …`):

| Model | Round 1 first token | Round 2 first token (×3) | Median | Recast "I go → you went" | Reply style |
|---|---|---|---|---|---|
| **openai/gpt-oss-120b** (reasoning low) | 0.42, 0.64 s | 0.66, 0.47, 0.53 s | **0.53 s** | **3/3** | 1 question, natural |
| openai/gpt-oss-20b (reasoning low) | 0.67, 0.65 s | 0.53, 0.61, 0.80 s | 0.61 s | 3/3 (round 2), 1/2 echoed the learner in round 1 | sometimes 2–3 questions |
| qwen/qwen3.8-27b (reasoning none) | — | 0.26, 0.28, 0.29 s | **0.28 s** | **1/3** | skips the correction, e.g. "Wow, two years is a long time!" |

**Decision:** Groq `openai/gpt-oss-120b` with `reasoning_effort=low` for the call (`GROQ_MODEL`). Qwen is
2× faster but the recast is the teaching value of the fast loop. Both are inside the plan's 300–500 ms
LLM budget; Gemini Flash-Lite matched gpt-oss on speed but its availability was unreliable on this day.

---

## R6 · 2026-12-10 · Slow-loop feedback JSON through Groq

**Setup:** `tutor.analyze_turn` with `LLM_PROVIDER` auto → groq, model gpt-oss-120b, reasoning medium,
`response_format=json_schema` (non-strict), Pydantic validation.
Input: "umm yesterday I go to office and the meeting was very much long. Since two years I am working
there, matlab I am having many work".

**Result:** 3.12 s, valid `TurnFeedback`, 5 mistakes:
go to office → went to the office (tense) · very much long → very long · Since two years I am working →
I have been working there for two years · I am having many work → I have a lot of work · matlab → meaning
(hindi_word, **low** impact). Explanations in clear Roman Hinglish. Filler "umm" correctly not counted.

**Observation:** no mistake was rated `high` impact; all were understandable. Ranking still works (the
Hindi filler is last). Watch whether `high` is ever used on real learner speech.

---

## R7 · 2026-12-10 · End-to-end call tests (headless)

**Setup:** `.claude/research/scripts/e2e_call_client.py` (aiortc) plays a WAV into `/api/offer` like a browser: 7 s silence,
then macOS voice "Rishi" (en_IN) saying "Yesterday I go to office and, umm, the meeting was very much long.
Since two years I am working there." (7.7 s), then silence. It records the bot audio and prints RTVI
messages (captions, speaking events, feedback cards).

| Run | Reply LLM | Result | Cause |
|---|---|---|---|
| 1 | Gemini 3.8 Flash | STT/TTS never connected; LLM 400 | sandbox blocked api.sarvam.ai; `thinking_level=minimal` unsupported |
| 2 | Gemini 3.8 Flash | Sarvam handshake timeouts, LLM timeout | network: HTTPS to api.sarvam.ai timed out (10 s) even outside the sandbox; Google fine |
| 3 | Gemini 3.8 Flash | **Sarvam STT worked**; no reply, bot audio 50 s of silence | Gemini 503 high demand (greeting and turn) |
| 4 | Groq gpt-oss-120b | WebRTC ICE "Connection failed" in 1 s | transient network change (clock/VPN); retry fine |
| **5** | **Groq gpt-oss-120b** | **PASS**: greeting, transcript, recast reply, spoken audio, feedback card | |

**Run 5 timeline** (seconds on the client clock):

| t | Event |
|---|---|
| 6.5 | bot ready |
| 7.2 / 7.5 | greeting text "Hi, good to hear you! How are you feeling about the project deadline?" / audio starts |
| 13.3 | learner starts speaking |
| ≈ 21.0 | learner's speech actually ends (13.3 − 0.2 s VAD start + 7.7 s audio) |
| 21.1 | Sarvam final transcript |
| 23.9 | end-of-turn decided (**≈ 2.9 s after speech ended**) |
| 24.8 | Groq reply text: "Oh, you went to the office today and the meeting was really long? How's the progress on your part of the project?" |
| 25.1 | bot audio starts (**1.2 s after end-of-turn, ≈ 4.1 s after speech ended**) |
| 29.7 | feedback card arrives (**5.8 s after end-of-turn**), while the bot is still talking |

**Per-service metrics (Pipecat TTFB):** Sarvam STT 0.63 s · Groq LLM 0.45 s (greeting 0.65 s) ·
Sarvam TTS 0.34–0.36 s. Services sum ≈ 1.2 s, inside the plan's 1–1.5 s budget.

**Findings:**
1. **End-of-turn is the bottleneck**: ≈ 2.9 s of the 4.1 s. The smart-turn model did not call the turn
   complete, so the 3 s max-silence cap ended it. Synthetic TTS speech may confuse it; needs a real-voice
   test before tuning `TURN_STOP_SECS` (trade-off: shorter cuts learners off while thinking).
2. **Sarvam verbatim mode keeps learner mistakes** ("I go to office", "um", "very much long", "Since two
   years"), the property the plan requires of the STT.
3. **Sarvam misheard "Yesterday" as "Today"**; Whisper large-v3-turbo (slow loop) got "Yesterday". The
   feedback card used Whisper's text, so it was right; the bot's recast said "today". One sample only; this
   is exactly what the Step 3 STT comparison must measure.
4. Recast worked as designed: one correction, said back naturally, then a question; no grammar lecture.
5. Feedback card: 4+ mistakes ranked (tense, tense, article [low], phrasing), fluency 158 wpm, 1 filler,
   0 pauses.

**Open:** browser test with a real voice (user), echo cancellation on speakers, interruption behaviour.

---

## R8 · 2026-12-10 · Provider key checks: Sarvam, Groq, ElevenLabs

**Question:** do the keys work for what the plan needs (streaming STT, TTS, fast LLM, STT comparison)?

| Provider | Check | Result |
|---|---|---|
| Sarvam | chat `sarvam-105b-conversations` (`scripts/sarvam_hello.py`) | ✅ "Hello!" |
| Sarvam | TTS bulbul:v3, voice priya, en-IN (one sentence) | ✅ 135 KB WAV in 1.77 s (non-streamed) |
| Sarvam | realtime STT in the call | ✅ (R7 run 5 and later); earlier failures were network (api.sarvam.ai unreachable), not the key |
| Groq | models list + streaming chat | ✅ see R5 |
| ElevenLabs | `/v1/user`, `/models`, `/voices` | first ❌ 401 `missing_permissions` (restricted key without user/models/voices read); ✅ 200 after the user enabled those read scopes |
| ElevenLabs | Scribe STT v1 / v2 (learner sentence) | ✅ 200 in 1.3–1.6 s |
| ElevenLabs | Flash v2.5 TTS (one sentence, non-streamed) | ✅ 200 in 0.8–2.3 s, ~44 KB MP3 |

ElevenLabs account: free tier, 75 / 10,000 credits used. Models available include eleven_v4, eleven_v4_turbo,
eleven_v3_conversational, eleven_flash_v2_5 and eleven_turbo_v2_5. 22 voices; one labelled Indian accent:
"Avani - Soft and Emotional" (`WTnybLRChAQj0OBHYZg4`).

**Early STT signal (one synthetic sample, not a conclusion):** reference "Yesterday I go to office and,
umm, the meeting was very much long. Since two years I am working there."

| STT | Transcript | Kept the mistakes? |
|---|---|---|
| ElevenLabs Scribe v1/v2 | "Yesterday I go to office and, um, the meeting was very much long. Since two years I am working there." | all, word for word |
| Whisper large-v3-turbo (slow loop) | "Yesterday I go to office and, um, …, since two years I am working there." | all |
| Sarvam saaras realtime, verbatim | "**Today** I go to office and um …" | yes, but "Yesterday" → "Today" |
| Sarvam (3-turn test, R9) | "**Two years** I am working…", "**Three months** I am learning…" | **dropped "Since"**, the very word that is the mistake |

→ Step 3 must measure "mistakes kept" across Sarvam, Scribe and Whisper on real learner clips; if the pattern holds,
Scribe may be the better streaming STT for a tutor even if Sarvam is better on Hindi words.

---

## R9 · 2026-12-10 · Browser feedback → real-tutor behaviour (voice, recast, repeat, "my mistakes")

**User's browser test:** (1) corrections on screen felt like they broke the call; the tutor should fix things
inside the conversation; (2) the tutor never spoke.

**Root cause of (2):** `@pipecat-ai/client-js` does not play the bot's audio itself (no `srcObject`/`play()`
in client-js or the SmallWebRTC transport); the page must attach the remote track to an `<audio>` element,
and `call.html` never did. Server-side Sarvam TTS was fine (headless recordings had speech).

**Decisions (user):** call screen + optional captions; no corrections panel during the call; summary at the
end; voice corrections = "recast + repeat" (always recast the top mistake; name the right form once when a
pattern repeats).

**Repeat-reminder iterations** (3-turn headless call: "Since two years I am working…", "Since three months
I am learning…", "It is very interesting for me…"):

| Version | Key for "same mistake" | Delivery to the reply LLM | Outcome |
|---|---|---|---|
| v1 | type + `corrected` text | system message appended to chat history | corrected strings were whole clauses ("I have been working there for two years"), so different sentences never matched |
| v2 | model-generated `rule` name + known rules passed back to the feedback model | same | detected; but **two** reminders fired in one reply ("we say 'I have been learning English' and 'for three months'") |
| v3 | + max one reminder per turn; Whisper preloaded | same | 1 reminder; first card 10.3 s → **3.4 s** with warm-up |
| v4 | + fuzzy rule match (same type, word-subset or Jaccard ≥ 0.6) + count once per card | same | "since + duration, not for" vs "since + duration" matched; **but the tutor ignored the note** in 1 of 3 runs |
| v5 | same | **system prompt** for exactly one reply (pending → armed on next learner turn → removed after reply) | builds and unit-tested; live check pending |

Lessons: an LLM-generated rule name is a better repeat key than the correction text but drifts between turns
(needs fuzzy matching); the model sometimes lists one mistake twice in a card; a note in the chat history
is weaker than the system prompt.

**"What mistakes have I made?" (user report):** the tutor said "I'm not able to point out the mistakes".
Cause: the reply LLM never saw the slow loop's results. Fix: the reply LLM's system prompt now carries
"MISTAKES SO FAR IN THIS CALL" (top 8 by count, then impact), refreshed after every feedback card, plus a rule
to answer from it. **Live result:** learner asked "Please tell me what mistakes I have done so far." → tutor
(0.6 s): "You said 'Since two years I am working in Bengaluru'; we say 'I have been working in Bengaluru for
two years.' … 'yesterday I go to office early'; we say 'Yesterday I went to the office early.' … are the main
ones. Keep it up…". The next card also caught "mistakes I have *done*" → "*made*".

**Frontend rewrite (Next.js 16.5, App Router, TS, Tailwind v4):** `web/` removed; backend API-only with CORS
for :3000; Next rewrites `/api/*` to FastAPI. The call hook uses a plain `RTCPeerConnection` (non-trickle ICE,
same RTVI messages as the headless client). Checks: `tsc` ✅, eslint ✅ (5 React 19 rule fixes: localStorage and
matchMedia via `useSyncExternalStore`, sidebar state derived during render), `next build` ✅ (had to move the
timer's `Date.now()` out of render for Cache Components prerendering), pytest 57 ✅, live call through the Next
proxy ✅ (recast, card, `end_call` → summary).

**Found on the way:** the user's own uvicorn on :8000 had run since 19:17 **without `--reload`**, so their
browser tests used stale code (no summary, old reminder logic). README now says to use `--reload`.

---

## R10 · 2026-12-10 · Accounts, 30-day memory, and the repeat-reminder experiments

*Written up afterwards (in the R11 session) from the code, the earlier session's checklist and `reminder.py`;
the raw transcripts of the reminder runs were not kept.*

**Accounts:** Better Auth (email + password) in the Next.js app (`frontend/src/lib/auth.ts`), with users and
sessions in Neon in Better Auth's own tables. FastAPI checks the same signed cookie itself
(`backend/app/auth.py`: HMAC-SHA256 with `BETTER_AUTH_SECRET`, then a `session` table lookup) so `/api/offer` and
`/api/progress` know who is calling. Verified live: sign-up, sign-in, wrong password rejected, signed-out visitors
redirected to `/login` (`frontend/src/proxy.ts`), calls without a valid session get 401, forged cookies rejected.
The optional hosted dashboard (`BETTER_AUTH_API_KEY`) works only through `ngrok http 3000`, with the tunnel
listed in `BETTER_AUTH_TRUSTED_ORIGINS`.

**30-day memory:** `calls` / `turns` / `mistakes` tables (`backend/db/schema.sql`), written card by card during a
call, purged after 30 days. At call start the tutor gets LEARNER HISTORY (recurring patterns with counts and a
7-day trend) and practice targets. Verified: the tutor greets by name and answered "what mistakes did I make last
call?" from history. `/progress` shows the same data.

**Env-loading bug:** Next.js reads env files only from `frontend/`, so the app didn't see the root `.env`
(`DATABASE_URL`, `BETTER_AUTH_SECRET`). Fix: `frontend/.env.local` is a symlink to `../.env`, so both servers read
one file and can't disagree on the secret.

**Repeat reminder (R9 v5 → v6):**

| Delivery | Spoken in |
|---|---|
| reminder in the reply model's system prompt for one reply | 0–1 of 5 tries |
| reminder as the last message before the reply | 0–5 of 8, depending on wording |
| **bot speaks a fixed sentence itself** (`backend/call/reminder.py`, `TTSSpeakFrame` before the reply) | built and unit-tested; judged "never spoken" in 3 live runs, but see R11 |

Decision: don't leave the reminder to the model; the bot says "By the way, we say 'X', not 'Y'." itself.

---

## R11 · 2026-12-10/11 · Checklist fixes: improvement claims, pronoun, reminder captions

**Prompt check** (Groq gpt-oss-120b, real call prompt, 8 runs per case, history = 1 earlier call, all patterns `new`):

| Case | Before | After |
|---|---|---|
| "Am I improving compared to last time?" | **8/8** claimed progress ("great progress", "clear improvement") | **0/8** (read by hand; all said "too early to tell"; 1 reply praised past tense "today" without a basis) |
| Learner says last call's mistake correctly | 0/8 claims | 0/8 |
| Recast pronoun, empty MISTAKES SO FAR | 0/8 first-person recasts | 0/8 |
| Recast pronoun, MISTAKES SO FAR filled with first-person corrections | 0/8 | 0/8 |
| History with one pattern marked `improving` (4 runs) | — | 4/4 still name the real improvement |

Cause of the improvement claims: `REPLY_PROMPT` said "say what improved and what still needs work" regardless of the
data. Fix: improvement may only be claimed for a pattern marked `improving`, and `history_section()` now adds a
"No mistake is marked improving yet … do not say they have improved" line when none is (a code guard, not only
prompt wording). The pronoun bug did not reproduce in 24 text runs; it most likely came from the v5 runs where the
model was told to "say" the first-person correction. A recast-as-"you" rule with an example was added as a guard.

**Reminder: it was being spoken all along; the captions hid it.** 4-turn headless call (turns 1–2 repeat
"since + duration"):
- Log order was fine (turn end arms at +0 ms, reply starts +5 ms later); the race I suspected from the
  Pipecat source didn't happen.
- `speaking reminder: …` was logged and Sarvam synthesised it (TTFB 0.5 s). Whisper on the recorded bot audio:
  "**By the way, we say for the past three months, not since three months.** How did the manager respond…".
- The page and the e2e client built tutor captions from RTVI `bot-transcription`, which Pipecat 1.18 builds only
  from **LLM** text frames. A `TTSSpeakFrame` reaches the client only as `bot-tts-text` / `bot-output`.
- Fix: captions now come from `bot-tts-text`, i.e. what the tutor actually speaks (`useCallSession.ts`,
  `types/bolenglish.ts`, `e2e_call_client.py`). No change to the reminder logic.

| Run | LLM | Reminder spoken? |
|---|---|---|
| 1 | Groq | ✅ (bot audio transcript; captions missed it: the bug) |
| 2 | Groq | ✅ caption shown; then Groq 429 cut the rest of the call |
| 3, 4 | Groq | ❌ invalid: Groq **daily token limit** (200k TPD, free tier) used up |
| 5 | Gemini Flash-Lite | ✅ caption, then the reply, then turn 4 |
| 6 | Gemini | queued but not spoken: Gemini 429 retries delayed turn 2's feedback past the last learner turn |
| 7 | Gemini | ❌ invalid: Gemini 429, no feedback |

→ Spoken in **3/3** runs where the repeat was detected before the next learner turn ended.

**Found on the way:**
- Groq free tier = 200k tokens/day for gpt-oss-120b; ~40 prompt-check requests + 4 calls used it up. Long test
  sessions need the Dev tier or Gemini for part of the testing.
- Gemini Flash-Lite as the reply model once spoke its "Thinking Process: 1. Analyze the user's input…" aloud
  (run 6). Groq is the default, but the Gemini fallback needs that text filtered before it is used for real.
- The feedback model wrote the correction as "for the past three months" in one run, so the reminder said it that way. Fine,
  but the `corrected` phrase can be longer than the minimal fix.

---

## R12 · 2026-12-15 · Shipping prep, phase 1: token budget, failover, Gemini guards

- **Tokens per 10-turn call (Groq, live):** ~26k = reply 11.1k (42%, prompt 663 → 1,179) + feedback 15.2k (58%,
  1.4–1.6k per card, 300–550 of it reasoning at `medium`). Free tier 200k/day ≈ **7 ten-turn calls/day**.
  Feedback reasoning is the bigger lever (not changed yet).
- **Context cap** (`trim_messages`, last 16 messages): reply prompt levels off at **~1,070 tokens** from reply 9 on
  (baseline kept growing every turn). Small saving on 10 turns; grows with call length.
- **Groq → Gemini failover:** `FailoverOn429` + `LLMSwitcher`; a simulated 429 on Groq's first request switched at
  once, re-ran that turn once, no loop (live, 2 calls). Feedback (`llm.structured`) also retries once on Gemini.
- **Gemini as reply model** (`gemini_reply_check.py`, 60 direct API runs): 0 leaks, 0 cut-offs at low/minimal ×
  150/400. Live through Pipecat: one reply cut to "Oh, you have" (142 of 150 tokens spent thinking) and **2/11 empty
  replies** (0 tokens, no error). Changes: `max_tokens` 150 → 400, thinking `minimal`, `ReplyGuard` (drops
  reasoning-looking replies; after an empty reply says "Could you say that again?" unless a retry starts within 1 s).
  Empty-reply cause not investigated further (decision: guard the symptom, no more live debugging).
- **Gemini backup latency:** 3–10 s to first word vs ~1 s on Groq → with friends, Groq's daily cap would make most
  calls slow. Groq Dev tier is likely needed to ship.
- **Feedback STT → ElevenLabs Scribe** (phase 2): one check, `scribe_v3` → 200 in 1.45 s, "Since three months, I am
  learning English for my job." (kept "Since", which Sarvam drops). Default `scribe_v3`; Whisper is the fallback
  per turn; faster-whisper now imported lazily. Credits per call: read from the ElevenLabs dashboard (key can't
  call `/v1/user`).
- **Phase 3 (unit-tested only, live check = user's browser test):** per-turn latency via `UserBotLatencyObserver`
  → `calls.latency` (p50/p95; caught a bug: "SarvamRealtimeS**TTS**ervice" matched "TTS", fixed by matching
  `TTSService`); "say it again" drill (reminder asks once, model's text muted for that turn, DRILL section for one
  reply, barge-in safe); "Stuck?" hint pill after 7 s of silence.
- **Phase 4 (deployment prep):** `GET /api/ice` (STUN default, TURN from env, signed-in only; server side uses the same
  list); `Dockerfile.backend` (no Whisper model), `frontend/Dockerfile`, `docker-compose.yml` (host networking for
  WebRTC UDP) + Caddy; `docs/DEPLOY.md`. `docker compose config` valid; images not built yet.
- **Seen once:** spoken false correction "we say 'the new design', not 'new design'" (feedback flagged an article the
  learner had said twice). A wrong card is cheap; a wrong *spoken* reminder isn't. Open.

---

## R13 · 2026-12-15 · First live calls on the deployment (phone, mobile data, Vercel + Railway)

- 2 calls, 23 measured turns: connected over TURN (TCP/TLS); **p50 1,372 ms** (end-of-turn 665, STT 662, LLM first
  token 98, TTS 386), **p95 4,421 ms** (LLM first token p95 3,118 ms, mostly call 1).
- Feedback STT: **32/32 sentences on ElevenLabs `scribe_v3`** (0.5–2.2 s), 0 Whisper fallbacks.
- Groq 429 on feedback from 10:48 (fell back to Gemini; replies stayed on Groq) → probably a per-minute limit; the
  logs now record Groq's reason + `retry-after` + token-budget headers to tell TPM from TPD.
- Bug: the drill spoke "we say '', not 'and'" (a deletion with an empty correction). Fixed: `drillable()` drills
  only swaps/insertions, never pure deletions.
- Open: both calls ended 10–40 s after "peer has stopped reading" audio errors (hang-up vs drop unknown); call 2
  had a barge-in on almost every reply (talking over vs speakerphone echo unknown; echoCancellation etc. are on).

---

## R14 · 2026-12-17 · Walkthrough of the new studio UI on the live deployment

Setup: built-in browser on https://bolenglish-snowy.vercel.app (800 px pane, plus a 375 px phone emulation), signed in
as the user, existing data: 3 calls, 48 sentences. No live voice call (the user tests calls themselves); one text turn.

- **API latency (the main problem):** `/api/health` 0.3 s, but `/api/profile` 3.5-4.4 s and `/api/progress` 5.9-7.0 s
  (4 runs). Cause: Railway runs in Amsterdam (`ams`), Neon in Singapore (`ap-southeast-1`), Vercel functions in
  `iad1`; every request opens fresh psycopg connections (sign-in check + 1-2 for data), each ~1.5 s across that
  distance. Effects: the hub shows a spinner ~4 s, then "0-day streak, 0 / 10 min" for up to 8 s more before the
  real numbers (1-day, 5.5 min); /progress sits on "loading" ~7 s; the rail's name/sign-out appears late. Call start
  (`load_memory`: purge, profile, history, create_call = 4 connections) likely adds ~6 s before the greeting: not
  measured, check in the Railway logs on the next call.
- **Numbers that disagree:** the same call is 203 wpm on /progress (`call_trends` averages turns with wpm 0 too) and
  218 on its scorecard (only turns with timing). 160-218 wpm also looks high for a learner; check the WPM measure.
- **Feedback attribution:** in call dc416045, turn 9 ("Yeah.") carries 5 mistakes that belong to turn 8, and turn 8 has
  "Where they want start" while the verbatim says "want to start" (the model used the streaming transcript or the
  history). The report shows them as "Also: ..." chips under "Yeah." A wrong correction erodes trust.
- **Layout at 768-1023 px** (small laptops, side-by-side windows): the 3-column lesson/mission grids break words one
  per line; the Hinglish inspector is hidden (lg only) while a phrase is pre-selected; the inspector sheet covers the
  left rail and floats 64 px up (spacing meant for the phone tab bar). On /call the session pill and the "N notes
  logged" badge overlap and hide the timer; mission objectives touch the pill. Phone (375 px) layouts are fine.
- **Smaller UX issues:** Escape doesn't close the lesson drawer; "Start practicing" opens the sign-in form, not sign-up
  ("Welcome back" for a new visitor); footer says "Create a free account" (unverified claim); landing preview
  waveform runs under the "3 notes logged" chip; generic sprint prompts read oddly for custom topics ("Describe your
  best memory connected to Philosophy."); hub recent calls show "Free talk" twice and no date; text mode shows
  "llm 3479 ms" to learners; calls made before this deploy have no tutor replies in the transcript (expected).
- **Works:** theme switch (instant, persists), public landing, auth guard redirects with `next`, onboarding data,
  lessons from the learner's own mistakes, lesson drawer, scorecard + underlines + Hinglish sheet, text mode (3.5 s),
  phone layouts with the bottom tab bar.

Decision: none yet; fixes to plan with the user. Biggest lever: put Railway (and Vercel functions) in the same region
as Neon (Singapore), or move Neon next to them, and reuse DB connections (psycopg pool) instead of one per query.

---

## R15 · 2026-12-17 · Call voice on ElevenLabs both ways; choosable tutors

- Trigger: the user heard broken/choppy tutor audio and suspected Whisper. Railway logs: no voice call since the
  14:xx deploy; the services line showed live STT = Sarvam realtime, TTS = Sarvam bulbul:v3 (priya), feedback STT =
  ElevenLabs scribe_v3 with Whisper only as a fallback. So Whisper was not in the voice path; the choppiness is the
  TTS or the network (India -> Railway Amsterdam -> back over TURN/TCP, R14). Not measured further.
- Decision (user): ElevenLabs for the call in both directions. Pipecat 1.18 ships `ElevenLabsRealtimeSTTService`
  (scribe_v2_realtime, websocket, `CommitStrategy.MANUAL` = our VAD + smart-turn still decide the turn, like Sarvam's
  `endpointing="manual"`) and `ElevenLabsTTSService` (eleven_flash_v2_5, voice per tutor, speed 0.95); both need
  only websockets/aiohttp, already in Pipecat's base install. `CALL_STT` / `CALL_TTS` = auto | elevenlabs | sarvam.
- Feedback STT stays Scribe v3, now without the Whisper fallback by default (`WHISPER_FALLBACK`): the deployed image
  has no Whisper model, so a fallback would download ~460 MB mid-call.
- Tutors: GET /v2/voices with the account key (200) lists 22 voices; picked Avani (WTnybLRChAQj0OBHYZg4, Indian,
  conversational, default), Alice (British educator), Chris (American conversational), George (British, warm).
  Each call sends `tutor`; the prompt gets the tutor's name and style. Portraits are illustrations (SVG), mouth
  driven by the tutor's audio level.
- Also removed (user): the in-call "N notes logged" badge/drawer (feedback only after the call) and Text Mode (UI).
- Not verified live yet: first-word latency and audio quality on ElevenLabs; compare with R13 (p50 1,372 ms on Sarvam).

---

## R16 · 2026-12-17 · Backend speed: pool, caches, region move

- Before (R14, live, signed in): `/api/profile` 3.5–4.4 s, `/api/progress` 5.9–7.0 s, `/api/health` 0.3 s; call offer
  → connected ~9 s (13:56 call). Causes: Railway `ams`, Neon Singapore, Vercel functions `iad1`; a new TLS connection
  for every query (sign-in check + 1–3 per request); call start ran purge, profile, history, create_call in a row.
- Changes: psycopg pool (1–10, health-checked, prepared statements off for PgBouncer); sign-in lookups cached 60 s
  (never past `expiresAt`); in-process read caches (profile 10 min, progress/history 60 s, finished reports) dropped
  by every write; /api/progress on one connection; call start loads profile + history in parallel, purge after the
  call; browser stale-while-revalidate cache (hub/progress/report); per-request timing logs.
- First local check (this Mac → Neon Singapore): new connection + query 4.5 s, the next pooled query 0.7 s.
- Deployed: Railway `api` now in Southeast Asia (`asia-southeast1-eqsg3a`, deployment 738aa6fd; a first scale left an
  `ams` replica running too, fixed with `railway scale --service api ams=0 southeast-asia=1`), Vercel functions `sin1`.
- **After** (same browser timing as R14, signed in, 2 runs): `/api/profile` 236 / 231 ms, `/api/progress` 393 / 202 ms,
  `/api/auth/get-session` 531 / 238 ms, `/api/health` 512 / 191 ms (network floor). Server side (timing log): uncached
  profile 166 ms, progress 157 ms; cached 1-28 ms. Profile ~15x and progress ~15-30x faster.
- Not measured yet: call offer → connected (was ~9 s) and voice latency from India; check on the user's next call.

---

## Open questions to settle with data

- End-of-turn: real-voice tests at `TURN_STOP_SECS` 3.0 vs 2.0 vs 1.5 → median wait and cut-off count.
- STT: Sarvam vs Whisper vs ElevenLabs Scribe on the 75 clips (WER + "mistakes kept"); blocked on human
  transcripts. Early sign (R8): Sarvam dropped "Since" twice and misheard "Yesterday"; Scribe kept everything.
- Does the feedback model ever use `impact=high` on real learners?
- Feedback latency: 5.8 s (Whisper on CPU ≈ 2–3 s + Groq ≈ 3 s). Could drop Whisper if Sarvam timestamps
  (`return_timestamps=True`) are good enough; measure.
