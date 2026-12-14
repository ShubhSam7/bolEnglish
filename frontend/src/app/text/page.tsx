"use client";

import { ArrowLeft, ArrowUp, ChevronDown, Loader2, Mic, Volume2, VolumeX } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { MistakeRow } from "@/components/MistakeRow";
import { getScenarios, scenarioLabel, sendTalk, sendText } from "@/lib/api";
import type { TurnResponse } from "@/types/bolenglish";

interface Turn extends TurnResponse {
  id: number;
  kind: "text" | "voice";
}

/** Browser speech for the tutor's reply (the real-time call uses Sarvam TTS instead). */
function speak(text: string) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "en-IN";
  u.rate = 0.95;
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}

function TurnView({ t }: { t: Turn }) {
  const fb = t.feedback;
  const f = t.fluency;
  return (
    <div className="animate-card-in space-y-3">
      <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-md border border-hairline bg-raised px-4 py-3">
        <p className="text-[15px]">{t.transcript}</p>
        <p className="mt-1.5 font-mono text-[11px] text-faint">
          {f ? `${f.words_per_minute} wpm · ${f.pause_count} pauses · ${f.fillers} fillers · ${f.self_corrections} self-corr · ` : ""}
          {t.timings_ms.asr ? `asr ${t.timings_ms.asr} ms · ` : ""}llm {t.timings_ms.llm} ms
        </p>
      </div>
      <div className="max-w-[85%] space-y-3 rounded-2xl rounded-bl-md border border-hairline bg-surface px-4 py-3">
        {fb.mistakes.length > 0 ? (
          <div className="space-y-3">{fb.mistakes.map((m, i) => <MistakeRow key={i} m={m} />)}</div>
        ) : (
          <p className="text-sm text-emerald-300">No mistakes. Nicely said.</p>
        )}
        {fb.mistakes.length > 0 && (
          <p className="border-t border-hairline pt-2.5 text-sm text-zinc-200">
            <span className="mr-1.5 font-mono text-[10px] uppercase tracking-widest text-faint">Natural</span>
            {fb.natural_version}
          </p>
        )}
        <p className="border-t border-hairline pt-2.5 text-[15px]">
          <span className="mr-1.5 font-mono text-[10px] uppercase tracking-widest text-faint">Tutor</span>
          {fb.reply}
        </p>
      </div>
    </div>
  );
}

export default function TextPage() {
  const [scenarios, setScenarios] = useState<string[]>([]);
  const [scenario, setScenario] = useState("free_talk");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [voiceOn, setVoiceOn] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const nextId = useRef(0);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getScenarios().then((s) => setScenarios(Object.keys(s)))
      .catch(() => setError("Can't reach the backend. Is uvicorn running on :8000?"));
  }, []);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, busy]);

  const run = useCallback(async (kind: Turn["kind"], req: () => Promise<TurnResponse>) => {
    setBusy(true);
    setError(null);
    try {
      const res = await req();
      setSessionId(res.session_id);
      setTurns((t) => [...t, { ...res, kind, id: ++nextId.current }]);
      if (voiceOn) speak(res.feedback.reply);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [voiceOn]);

  const submit = () => {
    const t = text.trim();
    if (!t || busy) return;
    setText("");
    run("text", () => sendText({ text: t, session_id: sessionId, scenario }));
  };

  const startRec = async () => {
    if (busy || recording) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunks.current = [];
      rec.ondataavailable = (e) => chunks.current.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((tr) => tr.stop());
        const blob = new Blob(chunks.current, { type: rec.mimeType });
        if (blob.size > 0) run("voice", () => sendTalk(blob, scenario, sessionId));
      };
      rec.start();
      recorder.current = rec;
      setRecording(true);
    } catch (e) {
      setError("Microphone not available: " + (e instanceof Error ? e.message : String(e)));
    }
  };
  const stopRec = () => {
    if (recorder.current?.state === "recording") recorder.current.stop();
    recorder.current = null;
    setRecording(false);
  };

  const changeScenario = (s: string) => {
    setScenario(s);
    setSessionId(null);     // a new scenario starts a new conversation
    setTurns([]);
  };

  return (
    <div className="relative flex h-screen flex-col overflow-hidden">
      <div className="absolute left-5 top-5 z-10 flex items-center gap-2">
        <Link href="/" className="flex h-9 items-center gap-1.5 rounded-full border border-hairline bg-white/[0.03] px-3.5 text-sm text-muted backdrop-blur-xl transition-colors hover:text-ink">
          <ArrowLeft size={14} /> Call
        </Link>
        <label className="relative flex h-9 items-center rounded-full border border-hairline bg-white/[0.03] pl-3.5 pr-8 text-sm text-muted backdrop-blur-xl hover:text-ink">
          <span className="sr-only">Practice scenario</span>
          <select value={scenario} onChange={(e) => changeScenario(e.target.value)}
                  className="cursor-pointer appearance-none bg-transparent capitalize outline-none [&>option]:bg-surface">
            {scenarios.length === 0 && <option value={scenario}>{scenarioLabel(scenario)}</option>}
            {scenarios.map((s) => <option key={s} value={s}>{scenarioLabel(s)}</option>)}
          </select>
          <ChevronDown size={14} className="pointer-events-none absolute right-3 text-faint" />
        </label>
        <button type="button" onClick={() => { setVoiceOn((v) => !v); speechSynthesis?.cancel(); }}
                aria-label={voiceOn ? "Mute tutor voice" : "Unmute tutor voice"}
                className="flex h-9 w-9 items-center justify-center rounded-full text-faint transition-colors hover:text-ink">
          {voiceOn ? <Volume2 size={16} /> : <VolumeX size={16} />}
        </button>
      </div>

      <div className="scroll-quiet flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl space-y-8 px-5 pb-10 pt-24">
          {turns.length === 0 && !busy && (
            <div className="pt-[18vh] text-center">
              <h1 className="text-xl font-medium">Text &amp; hold-to-talk</h1>
              <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted">
                Type a sentence (Hinglish chalega: “mujhe kal leave chahiye”), or hold the mic and speak.
                Every mistake comes back with a short Hinglish tip.
              </p>
            </div>
          )}
          {turns.map((t) => <TurnView key={t.id} t={t} />)}
          {busy && (
            <p className="flex items-center gap-2 font-mono text-xs text-faint">
              <Loader2 size={14} className="animate-spin" /> analysing
            </p>
          )}
          <div ref={endRef} />
        </div>
      </div>

      <div className="border-t border-hairline bg-canvas/80 px-5 py-4 backdrop-blur-xl">
        {error && <p className="mx-auto mb-2 max-w-2xl text-sm text-rose-300/90" role="alert">{error}</p>}
        <form className="mx-auto flex max-w-2xl items-center gap-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <button
            type="button"
            onPointerDown={startRec}
            onPointerUp={stopRec}
            onPointerLeave={stopRec}
            disabled={busy}
            aria-label="Hold to talk"
            className={`flex h-11 shrink-0 select-none items-center gap-2 rounded-full px-4 text-sm transition-colors disabled:opacity-40 ${
              recording ? "bg-rose-600 text-white" : "border border-hairline text-muted hover:text-ink"
            }`}
          >
            <Mic size={16} strokeWidth={1.75} /> {recording ? "Release to send" : "Hold to talk"}
          </button>
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Type in English or Hinglish…"
            className="h-11 min-w-0 flex-1 rounded-full border border-hairline bg-surface px-4 text-[15px] outline-none placeholder:text-faint focus:border-hairline-strong"
          />
          <button type="submit" disabled={busy || !text.trim()} aria-label="Send"
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-ink text-canvas transition-opacity disabled:opacity-25">
            <ArrowUp size={18} />
          </button>
        </form>
      </div>
    </div>
  );
}
