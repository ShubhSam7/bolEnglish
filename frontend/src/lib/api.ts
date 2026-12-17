import type {
  ApiError, CallReport, IceResponse, Profile, ProfileUpdate, ProgressResponse, ScenariosResponse, TextTurnRequest,
  TurnResponse,
} from "@/types/bolenglish";

/** All requests go to /api/*; next.config.ts proxies them to FastAPI on :8000. */
async function parse<T>(res: Response): Promise<T> {
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = (body as ApiError | null)?.detail;
    throw new Error(detail || `${res.status} ${res.statusText}`);
  }
  return body as T;
}

export async function getScenarios(): Promise<ScenariosResponse> {
  return parse(await fetch("/api/scenarios"));
}

export async function sendText(req: TextTurnRequest): Promise<TurnResponse> {
  return parse(await fetch("/api/text", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  }));
}

export async function sendTalk(audio: Blob, scenario: string, sessionId: string | null): Promise<TurnResponse> {
  const form = new FormData();
  form.append("audio", audio, audio.type.includes("mp4") ? "turn.mp4" : "turn.webm");
  form.append("scenario", scenario);
  if (sessionId) form.append("session_id", sessionId);
  return parse(await fetch("/api/talk", { method: "POST", body: form }));
}

export const scenarioLabel = (key: string) => key.replace(/_/g, " ");

/** Public STUN only: works on most home Wi-Fi when /api/ice can't be reached. */
export const FALLBACK_ICE_SERVERS: RTCIceServer[] = [{ urls: ["stun:stun.l.google.com:19302"] }];

/** STUN/TURN servers from the backend (TURN credentials live in its env, not in this bundle). */
export async function getIceServers(): Promise<RTCIceServer[]> {
  try {
    return (await parse<IceResponse>(await fetch("/api/ice"))).iceServers;
  } catch {
    return FALLBACK_ICE_SERVERS;
  }
}

/** The browser's IANA time zone, so "today" and streaks match the learner's own day. */
function timeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export async function getProgress(): Promise<ProgressResponse> {
  return parse(await fetch(`/api/progress?tz=${encodeURIComponent(timeZone())}`));
}

export async function getProfile(): Promise<Profile> {
  return parse(await fetch("/api/profile"));
}

export async function saveProfile(update: ProfileUpdate): Promise<Profile> {
  return parse(await fetch("/api/profile", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(update),
  }));
}

export async function getReport(callId: string): Promise<CallReport> {
  return parse(await fetch(`/api/calls/${encodeURIComponent(callId)}/report`));
}

/** True for the API's "please sign in" errors (401), so pages can send the learner to /login. */
export const needsSignIn = (e: unknown) => e instanceof Error && e.message.toLowerCase().includes("sign in");

/** Browser speech for a phrase (lessons, "Hear natural"): an Indian English voice when there is one. */
export function speak(text: string, rate = 0.95) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text);
  const voices = speechSynthesis.getVoices();
  const voice = voices.find((v) => v.lang === "en-IN") ?? voices.find((v) => v.lang.startsWith("en"));
  if (voice) u.voice = voice;
  u.lang = voice?.lang ?? "en-IN";
  u.rate = rate;
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}
