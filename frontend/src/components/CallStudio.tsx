"use client";

import { ArrowRight, Pointer, PointerOff, Target } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { AcousticOrb } from "@/components/AcousticOrb";
import { AppShell } from "@/components/AppShell";
import { CallDock } from "@/components/CallDock";
import { CausticsCanvas } from "@/components/CausticsCanvas";
import { LiveCaptions } from "@/components/LiveCaptions";
import { PillSelect } from "@/components/PillSelect";
import { StuckHint } from "@/components/StuckHint";
import { useTheme } from "@/components/ThemeProvider";
import { TutorAvatar } from "@/components/TutorAvatar";
import { useMediaQuery, useStoredString } from "@/hooks/useBrowserState";
import { useCallSession, type CallSession } from "@/hooks/useCallSession";
import { getProfile } from "@/lib/api";
import { useSession } from "@/lib/auth-client";
import { dropCache } from "@/lib/cache";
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

/**
 * Above the stage. Before the call: the mode as a small label and two dropdowns, Topic (free talk only;
 * sprints and missions show their fixed subject) and Level. During the call: one compact pill, mode + timer.
 */
function SessionBar({ mode, subject, topic, topics, level, onTopic, onLevel, editable, timer, timerUrgent }: {
  mode: CallMode; subject: string; topic: string; topics: string[]; level: Level; editable: boolean;
  onTopic: (t: string) => void; onLevel: (l: Level) => void; timer: string; timerUrgent: boolean;
}) {
  if (!editable) {
    return (
      <div className="float-pill flex h-10 max-w-full items-center gap-3 rounded-full border border-hairline bg-surface pl-4 pr-1.5 text-sm">
        {mode !== "free" && (
          <span className="shrink-0 font-mono text-[11px] uppercase tracking-[0.14em] text-accent">{MODE_LABEL[mode]}</span>
        )}
        <span className={`min-w-0 truncate text-muted ${mode === "free" ? "" : "hidden sm:block"}`}>{subject}</span>
        <span className={`shrink-0 rounded-full bg-subtle px-2.5 py-1 font-mono text-xs tabular-nums ${timerUrgent ? "text-correction" : "text-ink"}`}>
          {timer}
        </span>
      </div>
    );
  }
  const topicOptions = [{ value: ANYTHING, label: "Any topic" },
    ...[...new Set([...topics, ...(topic ? [topic] : [])])].map((t) => ({ value: t, label: t }))];
  return (
    <div className="mt-3 flex w-full max-w-md flex-col items-center gap-3">
      {/* Free talk needs no label; sprints and missions say what they are. */}
      {mode !== "free" && (
        <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-accent">
          {MODE_LABEL[mode]}{mode === "sprint" ? ` · ${timer}` : ""}
        </p>
      )}
      <div className="flex w-full flex-wrap justify-center gap-2">
        {mode === "free"
          ? <PillSelect label="Topic" value={topic} onChange={onTopic} options={topicOptions} />
          : <span className="flex h-10 max-w-full items-center rounded-full border border-hairline bg-surface px-4 text-sm shadow-[var(--shadow)]">
              <span className="truncate font-medium">{subject}</span>
            </span>}
        <PillSelect label="Level" value={level} onChange={(v) => onLevel(v as Level)}
                    options={LEVELS.map((l) => ({ value: l.value, label: l.label }))} />
      </div>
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
  const { theme } = useTheme();
  const call = useCallSession();
  const [touch, setTouch] = useState(true);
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
  // Then clear the finished call, so coming back to this page (Next.js keeps it alive) starts fresh instead of
  // sending the learner to the same scorecard again.
  const summaryCallId = call.summary?.call_id;
  const { reset } = call;
  const userId = useSession().data?.user.id;
  useEffect(() => {
    if (!summaryCallId) return;
    if (userId) dropCache(userId, "progress");          // streak and minutes changed: don't show the old copy
    router.push(`/report/${summaryCallId}`);
    reset();
  }, [summaryCallId, router, reset, userId]);

  // The water breathes with whoever is talking (RMS levels are small: scale them up, cap at 1).
  const { getLevels } = call;
  const audioLevel = useCallback(() => {
    const l = getLevels();
    return Math.min(1, Math.max(l.mic, l.tutor) * 3.5);
  }, [getLevels]);

  const subject = mission?.title ?? (topic || (opts.mode === "free" ? "Any topic" : "Your day"));
  const scorecardId = !call.inCall && !summaryCallId && call.callId && call.cards.length > 0 ? call.callId : null;
  const unsaved = call.summary && !call.summary.call_id;

  return (
    <AppShell locked={call.inCall} scroll={false}>
      {/* The canvas sits directly in this box so taps anywhere on the stage still make ripples. */}
      <div className="relative h-full">
      <CausticsCanvas theme={theme} interactive={touch} audioLevel={audioLevel} className="absolute inset-0" />
      <div className="relative flex h-full flex-col items-center overflow-y-auto px-5">
        <div className="flex w-full items-center justify-between gap-3 pt-4">
          <div className="min-w-0">
            {!idle && (
              <SessionBar mode={opts.mode} subject={subject} topic={topic} topics={profile?.topics ?? []}
                          level={chosenLevel} onTopic={setTopic} onLevel={setLevel} editable={false}
                          timer={sprint ? clock(live ? remaining : SPRINT_SECS) : clock(elapsed)}
                          timerUrgent={sprint && live && remaining <= 10} />
            )}
          </div>
          <button type="button" onClick={() => setTouch(!touch)} aria-pressed={touch}
                  title={touch ? "Water reacts to your touch" : "Water ignores touch"}
                  className="flex h-9 shrink-0 items-center gap-1.5 rounded-full border border-hairline bg-surface/90 px-3 text-xs text-muted hover:text-ink">
            {touch ? <Pointer size={13} /> : <PointerOff size={13} />} Touch {touch ? "on" : "off"}
          </button>
        </div>
        {idle && (
          <SessionBar mode={opts.mode} subject={subject} topic={topic} topics={profile?.topics ?? []}
                      level={chosenLevel} onTopic={setTopic} onLevel={setLevel} editable
                      timer={sprint ? clock(SPRINT_SECS) : clock(0)} timerUrgent={false} />
        )}

        {/* What this session asks of you, until the conversation is flowing */}
        {!live && ((sprint && opts.prompt) || mission) && (
          <div className="mt-6 max-w-xl text-center">
            {sprint && opts.prompt && <p className="display text-[28px] leading-tight">{opts.prompt}</p>}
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
          <p className="display float-text mt-1 text-2xl">{tutor.name}</p>
          <p className="text-xs text-muted">{tutor.accent}</p>
          <p className="mt-3 rounded-full bg-surface/85 px-3.5 py-1 font-mono text-[12px] text-ink" aria-live="polite">{statusText(call, tutor.name)}</p>
          <p className={`min-h-5 text-sm text-correction ${call.error ? "" : "invisible"}`} role="alert">{call.error}</p>
          {scorecardId && (
            <Link href={`/report/${scorecardId}`} onClick={reset} className="flex items-center gap-1.5 text-sm text-accent hover:underline">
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
        <CallDock className="sticky bottom-0 w-full shrink-0 pb-4 pt-3"
                  state={call.state} muted={call.muted} captionsOn={call.captionsOn}
                  onStart={() => call.start({ ...opts, topic: topic || undefined, level: chosenLevel, tutor: tutor.id })}
                  onEnd={call.end}
                  onToggleMute={call.toggleMute} onToggleCaptions={call.toggleCaptions} />
      </div>
      </div>
    </AppShell>
  );
}
