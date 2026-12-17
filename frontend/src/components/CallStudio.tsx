"use client";

import { ArrowRight, Target } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { AcousticOrb } from "@/components/AcousticOrb";
import { AppShell } from "@/components/AppShell";
import { CallDock } from "@/components/CallDock";
import { LiveCaptions } from "@/components/LiveCaptions";
import { StuckHint } from "@/components/StuckHint";
import { TutorAvatar } from "@/components/TutorAvatar";
import { useStoredString } from "@/hooks/useBrowserState";
import { useCallSession, type CallSession } from "@/hooks/useCallSession";
import { LEVELS, MISSIONS, MODE_LABEL } from "@/lib/practice";
import { DEFAULT_TUTOR, TUTOR_KEY, TUTORS, tutorById } from "@/lib/tutors";
import type { CallMode, CallOptions, Level } from "@/types/bolenglish";

const SPRINT_SECS = 60;
const MODES: CallMode[] = ["free", "sprint", "mission"];
const ORB = 300;

function statusText(call: CallSession, name: string): string {
  const suffix = call.muted ? " · muted" : "";
  switch (call.state) {
    case "idle": return call.summary ? "Opening your scorecard" : `${name} is ready when you are`;
    case "connecting": return `Calling ${name}`;
    case "thinking": return `${name} is thinking`;
    case "speaking": return `${name} is speaking` + suffix;
    case "ending": return "Preparing your scorecard";
    case "listening":
      if (call.learnerSpeaking) return (call.learnerPaused ? "Take your time" : "Listening") + suffix;
      return "Your turn" + suffix;
  }
}

/** Seconds since `startedAt`, updated twice a second (read only inside the interval, never during render). */
function useElapsed(startedAt: number | null): number {
  const [tick, setTick] = useState<{ startedAt: number; secs: number } | null>(null);
  useEffect(() => {
    if (!startedAt) return;
    const update = () => setTick({ startedAt, secs: Math.max(0, Math.floor((Date.now() - startedAt) / 1000)) });
    const first = setTimeout(update, 0);
    const id = setInterval(update, 500);
    return () => { clearTimeout(first); clearInterval(id); };
  }, [startedAt]);
  return startedAt && tick?.startedAt === startedAt ? tick.secs : 0;
}

const clock = (secs: number) => `${String(Math.floor(secs / 60)).padStart(2, "0")}:${String(secs % 60).padStart(2, "0")}`;

/** The call options from the URL (?mode=&scenario=&level=&topic=&prompt=), checked against known values. */
function useCallParams(): CallOptions & { mode: CallMode } {
  const q = useSearchParams();
  const mode = MODES.includes(q.get("mode") as CallMode) ? (q.get("mode") as CallMode) : "free";
  const level = LEVELS.some((l) => l.value === q.get("level")) ? (q.get("level") as Level) : undefined;
  return {
    mode,
    scenario: q.get("scenario") || (mode === "mission" ? MISSIONS[0].scenario : "free_talk"),
    level,                       // left out: the backend uses the learner's saved level
    topic: q.get("topic")?.slice(0, 60) || undefined,
    prompt: mode === "sprint" ? q.get("prompt")?.slice(0, 200) || undefined : undefined,
  };
}

/** Before the call: choose who to talk to. Saved for next time. */
function TutorPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  return (
    <div className="w-full max-w-2xl">
      <p className="mb-3 text-center font-mono text-[11px] uppercase tracking-[0.14em] text-faint">Choose your tutor</p>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Tutor">
        {TUTORS.map((t) => {
          const on = t.id === value;
          return (
            <button key={t.id} type="button" role="radio" aria-checked={on} onClick={() => onChange(t.id)}
                    className={`flex items-center gap-3 rounded-xl border p-2.5 text-left transition-colors ${
                      on ? "border-accent bg-accent-soft" : "border-hairline bg-surface hover:border-hairline-strong"
                    }`}>
              <TutorAvatar tutor={t} size={40} className="shrink-0 rounded-full" />
              <span className="min-w-0">
                <span className="block text-sm font-medium">{t.name}</span>
                <span className="block truncate text-xs text-muted">{t.accent}</span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

/**
 * The live call: the tutor's portrait inside the voice ring, a small session pill, captions on demand. Mistakes
 * are analysed silently in the background and shown only after the call, on the scorecard (/report/<id>).
 */
export function CallStudio() {
  const router = useRouter();
  const call = useCallSession();
  const opts = useCallParams();
  const [tutorId, setTutorId] = useStoredString(TUTOR_KEY, DEFAULT_TUTOR);
  const tutor = tutorById(tutorId);
  const elapsed = useElapsed(call.startedAt);
  const sprint = opts.mode === "sprint";
  const remaining = Math.max(0, SPRINT_SECS - elapsed);
  const mission = opts.mode === "mission" ? MISSIONS.find((m) => m.scenario === opts.scenario) : undefined;
  const live = call.inCall && call.state !== "connecting";
  const idle = call.state === "idle" && !call.summary;

  // The sprint ends itself after 60 seconds of talking.
  const { end, startedAt } = call;
  useEffect(() => {
    if (!sprint || !startedAt) return;
    const id = setTimeout(end, Math.max(0, startedAt + SPRINT_SECS * 1000 - Date.now()));
    return () => clearTimeout(id);
  }, [sprint, startedAt, end]);

  // The summary carries the saved call's id: open its scorecard.
  const summaryCallId = call.summary?.call_id;
  useEffect(() => {
    if (summaryCallId) router.push(`/report/${summaryCallId}`);
  }, [summaryCallId, router]);

  const subject = mission?.title ?? opts.topic ?? (opts.mode === "free" ? "Anything you like" : "Your day");
  const levelLabel = LEVELS.find((l) => l.value === opts.level)?.label;
  const scorecardId = !call.inCall && !summaryCallId && call.callId && call.cards.length > 0 ? call.callId : null;
  const unsaved = call.summary && !call.summary.call_id;

  return (
    <AppShell locked={call.inCall} scroll={false}>
      <div className="relative flex h-full flex-col items-center overflow-y-auto px-5">
        {/* Session pill */}
        <div className="mt-6 flex max-w-full items-center gap-3 rounded-full border border-hairline bg-surface py-1.5 pl-4 pr-1.5 text-sm shadow-[var(--shadow)]">
          <span className="shrink-0 font-mono text-[11px] uppercase tracking-[0.14em] text-accent">{MODE_LABEL[opts.mode]}</span>
          <span className="truncate text-ink">{subject}</span>
          {levelLabel && <span className="hidden shrink-0 text-faint sm:inline">· {levelLabel}</span>}
          <span className={`shrink-0 rounded-full bg-subtle px-2.5 py-1 font-mono text-xs tabular-nums ${
            sprint && live && remaining <= 10 ? "text-correction" : "text-muted"
          }`}>
            {sprint ? clock(live ? remaining : SPRINT_SECS) : clock(elapsed)}
          </span>
        </div>

        {/* What this session asks of you, until the conversation is flowing */}
        {!live && ((sprint && opts.prompt) || mission) && (
          <div className="mt-6 max-w-xl text-center">
            {sprint && opts.prompt && <p className="font-serif text-[28px] leading-tight">{opts.prompt}</p>}
            {mission && (
              <ul className="inline-flex flex-col gap-1.5 text-left text-sm text-muted">
                {mission.objectives.map((o) => (
                  <li key={o} className="flex gap-2"><Target size={14} className="mt-0.5 shrink-0 text-faint" />{o}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="flex w-full flex-1 flex-col items-center justify-center pb-40 pt-4">
          {/* The tutor's portrait inside the voice ring; the ring and the mouth follow the real audio. */}
          <div className="relative" style={{ width: ORB, height: ORB }}>
            <AcousticOrb state={call.state} getLevels={call.getLevels} learnerSpeaking={call.learnerSpeaking}
                         learnerPaused={call.learnerPaused} muted={call.muted} size={ORB} />
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <TutorAvatar tutor={tutor} size={ORB * 0.5}
                           className={`rounded-full transition-opacity duration-300 ${call.state === "connecting" ? "opacity-60" : ""}`} />
            </div>
          </div>
          <p className="mt-1 font-serif text-2xl">{tutor.name}</p>
          <p className="text-xs text-faint">{tutor.accent}</p>
          <p className="mt-3 text-[15px] text-ink" aria-live="polite">{statusText(call, tutor.name)}</p>
          <p className={`min-h-5 text-sm text-correction ${call.error ? "" : "invisible"}`} role="alert">{call.error}</p>
          {scorecardId && (
            <Link href={`/report/${scorecardId}`} className="flex items-center gap-1.5 text-sm text-accent hover:underline">
              Open your scorecard <ArrowRight size={14} />
            </Link>
          )}
          {unsaved && <p className="text-sm text-muted">This call couldn&rsquo;t be saved, so there is no scorecard.</p>}

          <div className="mt-4 w-full">
            {idle ? (
              <div className="flex justify-center"><TutorPicker value={tutor.id} onChange={setTutorId} /></div>
            ) : (
              <>
                <StuckHint state={call.state} learnerSpeaking={call.learnerSpeaking} />
                <div className="mt-2 flex w-full justify-center">
                  <LiveCaptions lines={call.captions} visible={call.captionsOn} />
                </div>
              </>
            )}
          </div>
        </div>

        <CallDock state={call.state} muted={call.muted} captionsOn={call.captionsOn}
                  onStart={() => call.start({ ...opts, tutor: tutor.id })} onEnd={call.end}
                  onToggleMute={call.toggleMute} onToggleCaptions={call.toggleCaptions} />
      </div>
    </AppShell>
  );
}
