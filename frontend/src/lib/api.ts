import type {
  ApiError, ProgressResponse, ScenariosResponse, TextTurnRequest, TurnResponse,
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

export async function getProgress(): Promise<ProgressResponse> {
  return parse(await fetch("/api/progress"));
}
