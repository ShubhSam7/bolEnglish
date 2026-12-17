/**
 * Contracts between the Next.js frontend and the FastAPI backend.
 *
 * Sources of truth (keep in sync):
 *   - REST:          backend/app/main.py, backend/app/tutor.py (Pydantic models)
 *   - Call signalling: backend/call/server.py (Pipecat SmallWebRTCRequestHandler)
 *   - Data channel:  Pipecat RTVI protocol 2.4 (label "rtvi-ai") + our server messages from
 *                    backend/call/session.py and backend/call/bot.py
 */

// ───────────────────────── REST ─────────────────────────

/** GET /api/health */
export interface HealthResponse {
  ok: true;
}

/** GET /api/scenarios: scenario key -> description shown to the tutor model. */
export type ScenariosResponse = Record<string, string>;

export type MistakeType =
  | "grammar"
  | "tense"
  | "article"
  | "preposition"
  | "word_choice"
  | "hindi_word"
  | "unnatural_phrasing"
  | "other";

export type Impact = "high" | "medium" | "low";

/** tutor.Mistake */
export interface Mistake {
  original: string;
  corrected: string;
  type: MistakeType;
  explanation_hinglish: string;
  /** Short general name of the pattern, e.g. "for + duration, not since" (may be ""). */
  rule: string;
  impact: Impact;
}

/** tutor.TutorReply (text / hold-to-talk mode) */
export interface TutorReply {
  corrected_sentence: string;
  natural_version: string;
  /** Ranked: most harmful to understanding first. */
  mistakes: Mistake[];
  /** The tutor's next conversational turn, in English. */
  reply: string;
}

/** asr.fluency_metrics */
export interface Fluency {
  words: number;
  words_per_minute: number;
  pause_count: number;
  fillers: number;
  self_corrections: number;
}

/** POST /api/text, JSON body */
export interface TextTurnRequest {
  text: string;
  session_id?: string | null;
  scenario?: string;
}

/** POST /api/talk, multipart/form-data: audio (file), session_id?, scenario */
export interface TalkTurnFields {
  audio: Blob;
  session_id?: string | null;
  scenario?: string;
}

/** Response of POST /api/text and POST /api/talk */
export interface TurnResponse {
  session_id: string;
  transcript: string;
  feedback: TutorReply;
  timings_ms: { llm: number; asr?: number };
  /** Only for /api/talk (voice). */
  fluency?: Fluency;
}

/** FastAPI error body (HTTPException) */
export interface ApiError {
  detail: string;
}

// ───────────────────── Call signalling: POST /api/offer ─────────────────────

export type Level = "beginner" | "intermediate" | "advanced";

/** free = open conversation on the learner's topics, sprint = 60-second impromptu talk, mission = roleplay. */
export type CallMode = "free" | "sprint" | "mission";

/** Sent as `requestData` with the offer; normalised by backend/app/tutor.py:normalize_call_options. */
export interface CallOptions {
  scenario: string;
  /** Left out: the backend uses the learner's saved level. */
  level?: Level;
  mode?: CallMode;
  /** Focus topic, e.g. "Cricket" (max 60 characters). */
  topic?: string;
  /** Sprint only: the speaking prompt the tutor reads out (max 200 characters). */
  prompt?: string;
  /** Which tutor (voice and name), see backend/app/tutors.py. */
  tutor?: string;
  /** Recurring mistakes to practise, e.g. "since 2 years -> for 2 years" (max 3 used). */
  practice?: string[];
}

/**
 * The browser gathers all ICE candidates first (no trickle), then POSTs the full offer.
 * PATCH /api/offer {pc_id, candidates[]} also exists for trickle ICE; we don't need it on
 * localhost. No STUN/TURN servers are configured on either side.
 */
export interface OfferRequest {
  sdp: string;
  type: "offer";
  pc_id?: string;
  restart_pc?: boolean;
  requestData: CallOptions;
}

export interface OfferResponse {
  sdp: string;
  type: "answer";
  pc_id: string;
}

// ───────────────────── Data channel (label "chat", RTVI protocol) ─────────────────────

export const RTVI_LABEL = "rtvi-ai";
export const RTVI_VERSION = "2.4.0";
export const DATA_CHANNEL_NAME = "chat";

/** Browser -> server */
export type ClientRtviMessage =
  | { label: typeof RTVI_LABEL; type: "client-ready"; id: string;
      data: { version: string; about: { library: string; library_version?: string; platform?: string } } }
  | { label: typeof RTVI_LABEL; type: "client-message"; id: string; data: { t: ClientMessageType; d?: unknown } };

/** Our app-level client messages (backend/call/bot.py `on_client_message`). */
export type ClientMessageType = "end_call";

/** GET /api/ice: STUN/TURN servers for the call's RTCPeerConnection (backend config.ice_servers). */
export interface IceResponse {
  iceServers: RTCIceServer[];
}

/** Server -> browser (the subset the UI uses; others are ignored). */
export type ServerRtviMessage =
  | { label: typeof RTVI_LABEL; type: "bot-ready"; id?: string; data: { version: string; about?: unknown } }
  | { label: typeof RTVI_LABEL; type: "user-started-speaking" }
  | { label: typeof RTVI_LABEL; type: "user-stopped-speaking" }
  | { label: typeof RTVI_LABEL; type: "bot-started-speaking" }
  | { label: typeof RTVI_LABEL; type: "bot-stopped-speaking" }
  | { label: typeof RTVI_LABEL; type: "user-transcription";
      data: { text: string; final: boolean; timestamp?: string; user_id?: string } }
  // What the tutor actually speaks, one sentence at a time, including lines the bot speaks without the
  // LLM (the repeat reminder). bot-transcription carries only LLM text, so it misses those.
  | { label: typeof RTVI_LABEL; type: "bot-tts-text"; data: { text: string } }
  | { label: typeof RTVI_LABEL; type: "error"; data: { error: string; fatal: boolean } }
  | { label: typeof RTVI_LABEL; type: "server-message"; data: CallServerMessage };

/** Pipecat WebRTC signalling over the same channel (audio-only calls only see peerLeft). */
export interface SignallingMessage {
  type: "signalling";
  message: { type: "peerLeft" | "renegotiate" | "trackStatus" };
}

/** Our server messages (payload of RTVI "server-message"). */
export type CallServerMessage = CallStarted | FeedbackCard | FeedbackError | CallSummary;

export interface CallStarted {
  type: "call_started";
  session_id: string;
  /** Saved call row (null for calls without an account/database). */
  call_id: string | null;
}

/** Slow-loop result for one learner turn (backend/call/session.py `_feedback`). */
export interface FeedbackCard {
  type: "feedback_card";
  turn: number;
  /** Sarvam streaming transcript (what drove the conversation). */
  transcript: string;
  /** Whisper verbatim transcript of the turn audio ("" if the turn was too short). */
  verbatim: string;
  fluency: Fluency | null;
  corrected_sentence: string;
  natural_version: string;
  /** All mistakes, ranked by impact. */
  mistakes: Mistake[];
  /** The first CARD_LIMIT (2) of `mistakes`. */
  top: Mistake[];
  feedback_ms: number;
}

export interface FeedbackError {
  type: "feedback_error";
  turn: number;
  transcript: string;
  error: string;
  feedback_ms: number;
}

/** Reply to client-message "end_call" (backend/call/session.py `summary`). */
export interface CallSummary {
  type: "call_summary";
  session_id: string;
  turns: number;
  top_mistakes: (Mistake & { count: number })[];
  other_mistakes: number;
  sentences: { said: string; natural: string; ok: boolean }[];
  fluency: {
    avg_words_per_minute: number;
    pause_count: number;
    fillers: number;
    self_corrections: number;
  } | null;
  /** Mistakes the tutor reminded the learner about by voice. */
  repeated: { original: string; corrected: string }[];
  /** The saved call, for /report/<call_id> (null without an account/database). */
  call_id?: string | null;
}

// ───────────────────── UI state ─────────────────────

export type CallState = "idle" | "connecting" | "listening" | "thinking" | "speaking" | "ending";

export interface CaptionLine {
  id: number;
  who: "learner" | "tutor";
  text: string;
  /** Learner text still being transcribed. */
  partial: boolean;
}

// ───────────────────── Progress: GET /api/progress (signed in) ─────────────────────

export type PatternTrend = "improving" | "still_frequent" | "steady" | "new";

/** A recurring mistake over the last 30 days (backend/app/store.py summarise_mistakes). */
export interface MistakePattern {
  original: string;        // most recent wording
  corrected: string;
  type: MistakeType;
  rule: string;
  explanation: string;
  impact: Impact;
  count: number;
  calls: number;
  recent: number;          // last 7 days
  earlier: number;         // days 8-30
  last_seen: string;       // ISO time
  trend: PatternTrend;
}

export interface CallTrend {
  call_id: string;
  started_at: string;
  scenario: string;
  level: Level;
  sentences: number;
  mistakes: number;
  avg_wpm: number | null;
  fillers_per_sentence: number | null;
}

/** One of the latest calls, newest first (store.recent_calls). */
export interface RecentCall {
  id: string;
  started_at: string;
  duration_s: number;
  scenario: string;
  mode: CallMode;
  topic: string | null;
  level: Level;
  sentences: number;
  /** 0-100, null when no sentence was analysed. */
  overall_score: number | null;
}

/** GET /api/progress?tz=<IANA zone> */
export interface ProgressResponse {
  user: { name: string; email: string };
  days: number;
  calls: number;
  sentences: number;
  mistakes_total: number;
  patterns: MistakePattern[];
  per_call: CallTrend[];   // oldest first
  /** Consecutive days with at least one analysed sentence, counted in the learner's time zone. */
  streak_days: number;
  today_minutes: number;
  /** The last seven days in the learner's time zone, oldest first: true = practised that day. */
  active_days_7d?: boolean[];
  recent_calls: RecentCall[];
}

// ───────────────────── Profile: GET/PUT /api/profile (signed in) ─────────────────────

export interface Profile {
  topics: string[];
  level: Level;
  daily_goal_mins: number;
  /** Null until onboarding is saved. */
  onboarded_at: string | null;
}

export type ProfileUpdate = Pick<Profile, "topics" | "level" | "daily_goal_mins">;

// ───────────────────── Post-call scorecard: GET /api/calls/{id}/report ─────────────────────

/** Same shape as a live card's mistake (store.build_report). */
export type ReportMistake = Mistake;

export interface ReportTurn {
  turn_no: number;
  /** Verbatim transcript (keeps mistakes), else the streaming one. */
  said: string;
  transcript: string;
  corrected: string;
  natural_version: string;
  tutor_reply: string;
  fluency: Fluency | null;
  /** Most harmful first. */
  mistakes: ReportMistake[];
}

export interface Scores {
  grammar: number | null;
  fluency: number | null;
  clarity: number | null;
  vocabulary: number | null;
  overall: number | null;
  sentences: number;
}

export interface CallReport {
  call: {
    id: string; started_at: string; ended_at: string | null; duration_s: number;
    scenario: string; level: Level; mode: CallMode; topic: string | null;
  };
  turns: ReportTurn[];
  scores: Scores;
  stats: { avg_wpm: number | null; fillers: number; words: number; mistakes: number };
  repeated: { original: string; corrected: string }[];
}
