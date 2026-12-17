"use client";

import { ArrowRight, ChevronDown, Target } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { AcousticOrb } from "@/components/AcousticOrb";
import { AppShell } from "@/components/AppShell";
import { CallDock } from "@/components/CallDock";
import { LiveCaptions } from "@/components/LiveCaptions";
import { StuckHint } from "@/components/StuckHint";
import { TutorAvatar } from "@/components/TutorAvatar";
import { useMediaQuery, useStoredString } from "@/hooks/useBrowserState";
import { useCallSession, type CallSession } from "@/hooks/useCallSession";
import { getProfile } from "@/lib/api";
import { LEVELS, MISSIONS, MODE_LABEL } from "@/lib/practice";
import { DEFAULT_TUTOR, TUTOR_KEY, TUTORS, tutorById } from "@/lib/tutors";
import type { CallMode, CallOptions, Level } from "@/types/bolenglish";

const SPRINT_SECS = 60;
const MODES: CallMode[] = ["free", "sprint", "mission"];
const ORB = 300;
const ORB_PHONE = 216;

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

const ANYTHING = "";

/** A compact select inside the session bar: the visible text plus a chevron, the native menu underneath. */
function BarSelect({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[];
}) {
  return (
    <label className="relative flex h-full min-w-0 items-center px-3 text-sm text-ink hover:bg-hover">
      <span className="sr-only">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}
              className="w-full min-w-0 cursor-pointer appearance-none truncate bg-transparent pr-5 outline-none [&>option]:bg-surface">
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      <ChevronDown size={14} className="pointer-events-none absolute right-3 text-faint" />
    </label>
  );
}

/**
 * The session bar. Before the call: the mode, and Topic and Level as real dropdowns (topic only for free talk;
 * sprints and missions have theirs fixed). During the call: mode, subject, level and the timer, read-only.
 */
function SessionBar({ mode, subject, topic, topics, level, onTopic, onLevel, editable, timer, timerUrgent }: {
  mode: CallMode; subject: string; topic: string; topics: string[]; level: Level; editable: boolean;
  onTopic: (t: string) => void; onLevel: (l: Level) => void; timer: string; timerUrgent: boolean;
}) {
  const topicOptions = [{ value: ANYTHING, label: "Any topic" },
    ...[...new Set([...topics, ...(topic ? [topic] : [])])].map((t) => ({ value: t, label: t }))];
  return (
    <div className="mt-6 flex h-10 max-w-full items-stretch divide-x divide-hairline overflow-hidden rounded-full border border-hairline bg-surface text-sm shadow-[var(--shadow)]">
      <span className="flex shrink-0 items-center pl-4 pr-3 font-mono text-[11px] uppercase tracking-[0.14em] text-accent">
        {MODE_LABEL[mode]}
      </span>
      {editable && mode === "free"
        ? <BarSelect label="Topic" value={topic} onChange={onTopic} options={topicOptions} />
        : <span className="flex min-w-0 items-center px-3"><span className="truncate">{subject}</span></span>}
      {editable
        ? <BarSelect label="Level" value={level} onChange={(v) => onLevel(v as Level)}
                     options={LEVELS.map((l) => ({ value: l.value, label: l.label }))} />
        : <span className="hidden shrink-0 items-center px-3 text-muted sm:flex">{LEVELS.find((l) => l.value === level)?.label}</span>}
      {/* The timer only means something once the call is on (a sprint shows its 60 s before too). */}
      {(!editable || mode === "sprint") && (
        <span className={`flex shrink-0 items-center pl-3 pr-4 font-mono text-xs tabular-nums ${timerUrgent ? "text-correction" : "text-muted"}`}>
          {timer}
        </span>
      )}
    </div>
  );
}

/** Before the call: choose who to talk to. Saved for next time. */
function TutorPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  return (
    <div className="w-full max-w-2xl">
      <p className="mb-3 text-center font-mono text-[11px] uppercase tracking-[0.14em] text-faint">Choose your tutor</p>
      {/* Phones: one swipeable row; wider screens: a grid that wraps to the space beside the menu. */}
      <div className="-mx-5 flex snap-x gap-2 overflow-x-auto px-5 pb-1 [scrollbar-width:none] sm:mx-0 sm:grid sm:grid-cols-[repeat(auto-fit,minmax(10.5rem,1fr))] sm:overflow-visible sm:px-0"
           role="radiogroup" aria-label="Tutor">
        {TUTORS.map((t) => {
          const on = t.id === value;
          return (
            <button key={t.id} type="button" role="radio" aria-checked={on} onClick={() => onChange(t.id)}
                    className={`flex min-w-[9.5rem] shrink-0 snap-start items-center gap-3 rounded-xl border p-2.5 text-left transition-colors sm:min-w-0 ${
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
  const orb = useMediaQuery("(max-width: 639px)") ? ORB_PHONE : ORB;
  // Topic and level start from the link (hub) and can be changed in the bar before the call.
  const [topic, setTopic] = useState(opts.topic ?? ANYTHING);
  const [level, setLevel] = useState<Level | null>(opts.level ?? null);
  const [profile, setProfile] = useState<{ topics: string[]; level: Level } | null>(null);
  useEffect(() => {
    getProfile().then((p) => setProfile({ topics: p.topics, level: p.level })).catch(() => {});
  }, []);
  const chosenLevel: Level = level ?? profile?.level ?? "intermediate";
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

  const subject = mission?.title ?? (topic || (opts.mode === "free" ? "Any topic" : "Your day"));
  const scorecardId = !call.inCall && !summaryCallId && call.callId && call.cards.length > 0 ? call.callId : null;
  const unsaved = call.summary && !call.summary.call_id;

  return (
    <AppShell locked={call.inCall} scroll={false}>
      <div className="relative flex h-full flex-col items-center overflow-y-auto px-5">
        <SessionBar mode={opts.mode} subject={subject} topic={topic} topics={profile?.topics ?? []}
                    level={chosenLevel} onTopic={setTopic} onLevel={setLevel} editable={idle}
                    timer={sprint ? clock(live ? remaining : SPRINT_SECS) : clock(elapsed)}
                    timerUrgent={sprint && live && remaining <= 10} />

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

        <div className="flex w-full flex-1 flex-col items-center justify-center pb-6 pt-4">
          {/* The tutor's portrait inside the voice ring; the ring and the mouth follow the real audio. */}
          <div className="relative" style={{ width: orb, height: orb }}>
            <AcousticOrb state={call.state} getLevels={call.getLevels} learnerSpeaking={call.learnerSpeaking}
                         learnerPaused={call.learnerPaused} muted={call.muted} size={orb} />
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <TutorAvatar tutor={tutor} size={orb * 0.5}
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

        {/* In the page flow and stuck to the bottom: it never covers the tutor cards or captions. */}
        <CallDock className="sticky bottom-0 w-full shrink-0 bg-canvas pb-4 pt-3"
                  state={call.state} muted={call.muted} captionsOn={call.captionsOn}
                  onStart={() => call.start({ ...opts, topic: topic || undefined, level: chosenLevel, tutor: tutor.id })}
                  onEnd={call.end}
                  onToggleMute={call.toggleMute} onToggleCaptions={call.toggleCaptions} />
      </div>
    </AppShell>
  );
}
