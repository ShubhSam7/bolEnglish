"use client";

import { ArrowRight, NotebookPen, Target } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { AcousticOrb } from "@/components/AcousticOrb";
import { AppShell } from "@/components/AppShell";
import { CallDock } from "@/components/CallDock";
import { CallNotes, notesLogged } from "@/components/CallNotes";
import { LiveCaptions } from "@/components/LiveCaptions";
import { StuckHint } from "@/components/StuckHint";
import { useCallSession, type CallSession } from "@/hooks/useCallSession";
import { LEVELS, MISSIONS, MODE_LABEL, sessionTitle } from "@/lib/practice";
import type { CallMode, CallOptions, Level } from "@/types/bolenglish";

const SPRINT_SECS = 60;
const MODES: CallMode[] = ["free", "sprint", "mission"];

function statusText(call: CallSession): string {
  const suffix = call.muted ? " · muted" : "";
  switch (call.state) {
    case "idle": return call.summary ? "Opening your scorecard" : "Ready when you are";
    case "connecting": return "Connecting to your tutor";
    case "thinking": return "Tutor is thinking";
    case "speaking": return "Tutor speaking" + suffix;
    case "ending": return "Wrapping up your scorecard";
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
  const scenario = q.get("scenario") || (mode === "mission" ? MISSIONS[0].scenario : "free_talk");
  return {
    mode, scenario,
    level,
    topic: q.get("topic")?.slice(0, 60) || undefined,
    prompt: mode === "sprint" ? q.get("prompt")?.slice(0, 200) || undefined : undefined,
  };
}

/**
 * The live call: a quiet stage with the orb, a small session pill, captions on demand, and Natural Flow's
 * silent log behind a badge. When the call ends, the saved scorecard opens.
 */
export function CallStudio() {
  const router = useRouter();
  const call = useCallSession();
  const opts = useCallParams();
  const [notesOpen, setNotesOpen] = useState(false);
  const elapsed = useElapsed(call.startedAt);
  const sprint = opts.mode === "sprint";
  const remaining = Math.max(0, SPRINT_SECS - elapsed);
  const mission = opts.mode === "mission" ? MISSIONS.find((m) => m.scenario === opts.scenario) : undefined;
  const live = call.inCall && call.state !== "connecting";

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

  const n = notesLogged(call.cards);
  const title = sessionTitle(opts.mode, opts.scenario, opts.topic ?? null);
  const levelLabel = LEVELS.find((l) => l.value === opts.level)?.label;
  const unsaved = call.summary && !call.summary.call_id;
  const lostSummary = !call.inCall && !call.summary && call.callId && call.cards.length > 0;

  return (
    <AppShell locked={call.inCall} scroll={false}>
      <div className="relative flex h-full flex-col items-center">
        {/* Session pill */}
        <div className="mt-6 flex max-w-[calc(100%-2rem)] items-center gap-3 rounded-full border border-hairline bg-surface px-4 py-2 text-sm shadow-[var(--shadow)]">
          <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-accent">{MODE_LABEL[opts.mode]}</span>
          <span className="truncate text-ink">{mission?.title ?? title.replace(/^(Free talk|Sprint) · /, "")}</span>
          {levelLabel && <span className="hidden text-faint sm:inline">{levelLabel}</span>}
          <span className={`font-mono tabular-nums ${sprint && live && remaining <= 10 ? "text-correction" : "text-muted"}`}>
            {sprint ? clock(live ? remaining : SPRINT_SECS) : clock(elapsed)}
          </span>
        </div>

        {/* Silent log badge, right edge */}
        <button type="button" onClick={() => setNotesOpen(true)}
                className="absolute right-4 top-6 flex h-10 items-center gap-2 rounded-full border border-hairline bg-surface px-3.5 font-mono text-xs text-muted shadow-[var(--shadow)] hover:text-ink sm:right-6">
          <NotebookPen size={14} className={n > 0 ? "text-accent" : ""} />
          <span className="tabular-nums">{n}</span><span className="hidden sm:inline">note{n === 1 ? "" : "s"} logged</span>
        </button>

        <div className="flex w-full flex-1 flex-col items-center justify-center px-6 pb-40">
          {/* Brief: what this session asks of you (hidden once the conversation is flowing) */}
          {!live && ((sprint && opts.prompt) || mission) && (
            <div className="mb-2 max-w-lg text-center">
              {sprint && opts.prompt && <p className="font-serif text-2xl leading-snug">{opts.prompt}</p>}
              {mission && (
                <ul className="inline-flex flex-col gap-1.5 text-left text-sm text-muted">
                  {mission.objectives.map((o) => (
                    <li key={o} className="flex gap-2"><Target size={14} className="mt-0.5 shrink-0 text-faint" />{o}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <AcousticOrb state={call.state} getLevels={call.getLevels} learnerSpeaking={call.learnerSpeaking}
                       learnerPaused={call.learnerPaused} muted={call.muted} />
          <div className="mt-1 flex flex-col items-center gap-1.5">
            <p className="text-[15px] text-ink" aria-live="polite">{statusText(call)}</p>
            <p className={`min-h-5 text-sm text-correction ${call.error ? "" : "invisible"}`} role="alert">{call.error}</p>
            {lostSummary && (
              <Link href={`/report/${call.callId}`} className="flex items-center gap-1.5 text-sm text-accent hover:underline">
                Open your scorecard <ArrowRight size={14} />
              </Link>
            )}
            {unsaved && (
              <button type="button" onClick={() => setNotesOpen(true)} className="text-sm text-accent hover:underline">
                See this call&rsquo;s notes
              </button>
            )}
          </div>
          <div className="mt-2 w-full">
            <StuckHint state={call.state} learnerSpeaking={call.learnerSpeaking} />
          </div>
          <div className="mt-2 flex w-full justify-center">
            <LiveCaptions lines={call.captions} visible={call.captionsOn} />
          </div>
        </div>

        <CallDock state={call.state} muted={call.muted} captionsOn={call.captionsOn}
                  onStart={() => call.start(opts)} onEnd={call.end}
                  onToggleMute={call.toggleMute} onToggleCaptions={call.toggleCaptions} />
      </div>

      <CallNotes open={notesOpen} onClose={() => setNotesOpen(false)} cards={call.cards} summary={unsaved ? call.summary : null}
                 feedbackErrors={call.feedbackErrors} />
    </AppShell>
  );
}
