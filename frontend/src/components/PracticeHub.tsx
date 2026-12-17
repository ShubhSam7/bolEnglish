"use client";

import { ArrowRight, Check, ChevronRight, Flame, Phone, Settings2, Shuffle, Target, Timer, Volume2, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { CausticsCanvas } from "@/components/CausticsCanvas";
import { Label, SectionHead } from "@/components/Editorial";
import { useTheme } from "@/components/ThemeProvider";
import { useStoredSet } from "@/hooks/useBrowserState";
import { scenarioLabel, speak } from "@/lib/api";
import {
  callHref, formatDuration, greeting, LEVELS, MISSIONS, recommendLessons, sessionTitle, sprintPrompts,
  type Lesson,
} from "@/lib/practice";
import type { Level, Profile, ProgressResponse } from "@/types/bolenglish";

const PRACTISED_KEY = "bol.lessons.practised";

function Telemetry({ progress, goal, drills }: { progress: ProgressResponse | null; goal: number; drills: number }) {
  // Until progress arrives, show placeholders rather than a misleading "0-day streak".
  const loading = progress === null;
  const streak = progress?.streak_days ?? 0;
  const today = progress?.today_minutes ?? 0;
  const pct = loading ? 0 : Math.min(100, Math.round((today / goal) * 100));
  const pill = "flex h-10 items-center gap-2.5 rounded-full border border-hairline bg-surface px-4 font-mono text-[13px]";
  return (
    <div className="flex flex-wrap items-center gap-2.5">
      <span className={pill} title="Days in a row with at least one analysed sentence">
        <Flame size={15} strokeWidth={1.75} className={streak > 0 ? "text-accent" : "text-faint"} />
        <span className="tabular-nums text-ink">{loading ? "–" : streak}-day streak</span>
      </span>
      <span className={pill} title="Minutes spoken on calls today, and micro-lessons practised">
        <span className="tabular-nums text-muted">
          <span className="text-ink">{loading ? "–" : today % 1 === 0 ? today : today.toFixed(1)}</span> / {goal} min
        </span>
        <span className="h-1 w-20 overflow-hidden rounded-full bg-subtle" role="progressbar" aria-valuenow={pct}
              aria-valuemin={0} aria-valuemax={100} aria-label="Daily goal">
          <span className="block h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
        </span>
        {drills > 0 && <span className="text-faint">+{drills} drill{drills === 1 ? "" : "s"}</span>}
      </span>
    </div>
  );
}

function FreeTalkCard({ profile }: { profile: Profile }) {
  const { theme } = useTheme();
  const [topic, setTopic] = useState<string | null>(null);
  const [level, setLevel] = useState<Level>(profile.level);
  return (
    <div className="relative overflow-hidden rounded-[20px] border border-hairline">
      <CausticsCanvas theme={theme} interactive className="absolute inset-0" />
      <div className="relative flex min-h-[340px] flex-col p-6 sm:p-9">
        <div className="flex items-center justify-between">
          <span className="rounded-full border border-hairline bg-surface/85 px-3 py-1 font-mono text-[11px] text-muted">Free Talk</span>
          <Link href="/onboarding" className="flex items-center gap-1 rounded-full bg-surface/85 px-3 py-1 text-xs text-muted hover:text-ink">
            <Settings2 size={13} /> Edit topics
          </Link>
        </div>
        <h2 className="display float-text mt-6 max-w-xl text-[clamp(34px,4.6vw,52px)] font-bold leading-[1.02]">
          Just talk. <span className="accent-serif text-accent">We&rsquo;ll take notes.</span>
        </h2>
        <p className="mt-3 max-w-md text-[15px] text-muted">
          Pick a topic to open with, or let the conversation wander. Your scorecard is ready the moment you hang up.
        </p>

        <div className="mt-6 flex flex-wrap gap-2" role="group" aria-label="Focus topic">
          {profile.topics.map((t) => (
            <button key={t} type="button" aria-pressed={topic === t} onClick={() => setTopic(topic === t ? null : t)}
                    className={`h-9 rounded-full border px-3.5 text-sm transition-colors ${
                      topic === t ? "border-accent bg-surface text-ink shadow-[inset_0_0_0_1px_var(--accent)]" : "border-hairline bg-surface/85 text-muted hover:text-ink"
                    }`}>
              {t}
            </button>
          ))}
        </div>

        <div className="mt-auto flex flex-wrap items-center justify-between gap-4 pt-8">
          <div className="flex rounded-full border border-hairline bg-surface/90 p-0.5" role="radiogroup" aria-label="Level">
            {LEVELS.map((l) => (
              <button key={l.value} type="button" role="radio" aria-checked={level === l.value} onClick={() => setLevel(l.value)}
                      className={`h-8 rounded-full px-3 text-xs transition-colors ${
                        level === l.value ? "bg-subtle text-ink" : "text-muted hover:text-ink"
                      }`}>
                {l.label}
              </button>
            ))}
          </div>
          <Link href={callHref({ mode: "free", scenario: "free_talk", level, topic: topic ?? undefined })}
                className="float-pill flex h-12 items-center gap-2 rounded-full bg-cta px-6 text-sm font-medium text-on-cta hover:opacity-90">
            <Phone size={16} strokeWidth={1.75} /> Start Voice Call
          </Link>
        </div>
      </div>
    </div>
  );
}

function SprintCard({ profile }: { profile: Profile }) {
  const prompts = sprintPrompts(profile.topics);
  // Start from a prompt chosen by the date, so the card is stable on reload but changes daily.
  const [i, setI] = useState(() => Math.floor(Date.now() / 86_400_000) % prompts.length);
  const cur = prompts[i % prompts.length];
  const shuffle = () => setI((n) => (n + 1 + Math.floor(Math.random() * (prompts.length - 1))) % prompts.length);
  return (
    <section className="flex flex-col rounded-2xl border border-hairline bg-surface p-6 sm:p-7">
      <div className="flex items-center justify-between">
        <Label>60-second impromptu sprint</Label>
        <span className="flex items-center gap-1.5 font-mono text-sm tabular-nums text-accent">
          <Timer size={15} strokeWidth={1.75} /> 0:60
        </span>
      </div>
      <p className="mt-4 text-xs text-faint">{cur.topic}</p>
      <p className="display mt-1 text-[26px] leading-[1.15]">{cur.prompt}</p>
      <div className="mt-auto flex items-center gap-2 pt-8">
        <button type="button" onClick={shuffle} disabled={prompts.length < 2} aria-label="Another prompt"
                className="flex h-11 w-11 items-center justify-center rounded-full border border-hairline text-muted hover:text-ink disabled:opacity-40">
          <Shuffle size={16} />
        </button>
        <Link href={callHref({ mode: "sprint", level: profile.level, topic: cur.topic, prompt: cur.prompt })}
              className="flex h-11 flex-1 items-center justify-center gap-2 rounded-full bg-cta text-sm font-medium text-on-cta hover:opacity-90">
          Start 60s Sprint <ArrowRight size={15} />
        </Link>
      </div>
    </section>
  );
}

function Drill({ lesson, practised, onPractised, onClose }: {
  lesson: Lesson; practised: boolean; onPractised: (on: boolean) => void; onClose: () => void;
}) {
  return (
    <div className="animate-card-in rounded-2xl border border-hairline bg-surface p-5 sm:p-6" role="region" aria-label={`Drill: ${lesson.title}`}>
      <div className="flex items-start justify-between gap-4">
        <div>
          <Label className="text-accent">{lesson.kind} drill</Label>
          <p className="mt-1.5 font-medium">{lesson.title}</p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close drill" className="rounded-md p-1.5 text-faint hover:text-ink">
          <X size={16} />
        </button>
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div>
          <Label>Avoid</Label>
          <p className="mt-1 text-muted line-through decoration-correction/70">{lesson.avoid}</p>
        </div>
        <div className="border-l-2 border-accent pl-3">
          <Label>Natural</Label>
          <p className="mt-1 text-ink">{lesson.natural}</p>
        </div>
      </div>
      <p className="mt-4 rounded-xl bg-subtle p-3.5 text-sm leading-relaxed text-ink">{lesson.explanation}</p>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => speak(lesson.natural, 0.9)}
                className="flex h-10 items-center gap-2 rounded-full border border-hairline-strong px-4 text-sm hover:bg-hover">
          <Volume2 size={15} /> Listen
        </button>
        <button type="button" onClick={() => onPractised(!practised)} aria-pressed={practised}
                className={`flex h-10 items-center gap-2 rounded-full px-4 text-sm font-medium ${
                  practised ? "border border-accent bg-accent-soft text-ink" : "bg-cta text-on-cta hover:opacity-90"
                }`}>
          <Check size={15} /> {practised ? "Practised" : "Mark Practiced"}
        </button>
        <span className="text-xs text-faint">
          Say it out loud three times. {lesson.source === "yours" ? "From your own recent calls." : "Common for Hindi speakers."}
        </span>
      </div>
    </div>
  );
}

function Lessons({ progress, practised, setPractised }: {
  progress: ProgressResponse | null; practised: ReadonlySet<string>; setPractised: (id: string, on: boolean) => void;
}) {
  const lessons = recommendLessons(progress);
  const [openId, setOpenId] = useState<string | null>(null);
  const open = lessons.find((l) => l.id === openId) ?? null;
  return (
    <div className="space-y-3">
      <div className="flex items-baseline justify-between">
        <Label>Recommended micro-lessons</Label>
        <span className="font-mono text-xs text-faint">{lessons.filter((l) => practised.has(l.id)).length}/3 practised</span>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {lessons.map((l) => (
          <button key={l.id} type="button" onClick={() => setOpenId(openId === l.id ? null : l.id)} aria-expanded={openId === l.id}
                  className={`group flex flex-col rounded-2xl border bg-surface p-4 text-left transition-colors ${
                    openId === l.id ? "border-accent" : "border-hairline hover:border-hairline-strong"
                  }`}>
            <div className="flex items-center justify-between">
              <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-accent">{l.kind}</span>
              {practised.has(l.id) && <Check size={15} className="text-accent" aria-label="Practised" />}
            </div>
            <p className="mt-2.5 text-sm font-medium">{l.title}</p>
            <p className="mt-1.5 line-clamp-1 text-sm text-muted line-through decoration-correction/60">{l.avoid}</p>
            <span className="mt-auto flex items-center gap-1 pt-3 text-xs text-faint group-hover:text-ink">
              {openId === l.id ? "Close drill" : "Open drill"} <ChevronRight size={13} className={openId === l.id ? "rotate-90" : ""} />
            </span>
          </button>
        ))}
      </div>
      {open && <Drill lesson={open} practised={practised.has(open.id)}
                      onPractised={(on) => setPractised(open.id, on)} onClose={() => setOpenId(null)} />}
    </div>
  );
}

function Missions({ level }: { level: Level }) {
  return (
    <section aria-labelledby="missions" className="space-y-6">
      <SectionHead index="03" id="missions" title="Roleplay missions" aside="Real situations with a goal. The tutor plays the other side." />
      <div className="grid gap-px overflow-hidden rounded-2xl border border-hairline bg-hairline md:grid-cols-3">
        {MISSIONS.map((m) => (
          <article key={m.scenario} className="flex flex-col bg-surface p-5">
            <p className="font-medium">{m.title}</p>
            <p className="mt-1 text-sm text-muted">{m.role}</p>
            <ul className="mt-4 space-y-2">
              {m.objectives.map((o) => (
                <li key={o} className="flex gap-2.5 text-sm">
                  <Target size={14} strokeWidth={1.75} className="mt-0.5 shrink-0 text-faint" />{o}
                </li>
              ))}
            </ul>
            <div className="mt-auto pt-6">
              <Link href={callHref({ mode: "mission", scenario: m.scenario, level })}
                    className="flex h-10 items-center justify-center gap-2 rounded-full border border-hairline text-sm transition-colors hover:border-hairline-strong hover:bg-hover">
                Start mission <ArrowRight size={14} />
              </Link>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}

function RecentCalls({ progress }: { progress: ProgressResponse | null }) {
  const calls = progress?.recent_calls.slice(0, 3) ?? [];
  return (
    <section aria-labelledby="recent" className="space-y-6">
      <SectionHead index="04" id="recent" title="Recent sessions"
                   aside={<Link href="/progress" className="flex items-center gap-1 text-sm text-muted hover:text-ink">View all in Progress <ArrowRight size={14} /></Link>} />
      {calls.length ? (
        <div className="overflow-hidden rounded-2xl border border-hairline">
          <table className="w-full text-sm">
            <thead className="bg-subtle text-left font-mono text-[10px] uppercase tracking-[0.14em] text-faint">
              <tr>
                <th className="px-4 py-2.5 font-normal">Date</th>
                <th className="px-4 py-2.5 font-normal">Session</th>
                <th className="hidden px-4 py-2.5 font-normal sm:table-cell">Duration</th>
                <th className="px-4 py-2.5 text-right font-normal">Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-hairline bg-surface">
              {calls.map((c) => (
                <tr key={c.id} className="group">
                  <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-muted">
                    <Link href={`/report/${c.id}`}>{new Date(c.started_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</Link>
                  </td>
                  <td className="max-w-0 px-4 py-3">
                    <Link href={`/report/${c.id}`} className="block truncate group-hover:text-accent">{sessionTitle(c.mode, c.scenario, c.topic)}</Link>
                  </td>
                  <td className="hidden px-4 py-3 font-mono text-xs tabular-nums text-muted sm:table-cell">{formatDuration(c.duration_s)}</td>
                  <td className="px-4 py-3 text-right">
                    <Link href={`/report/${c.id}`} className="font-mono text-base tabular-nums text-ink">{c.overall_score ?? "–"}</Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="rounded-2xl border border-dashed border-hairline p-6 text-sm text-muted">
          {progress ? "Your calls will show up here, each with its scorecard." : "Loading your sessions…"}
        </p>
      )}
    </section>
  );
}

/** The signed-in home: today's numbers, then four numbered sections. */
export function PracticeHub({ name, profile, progress }: {
  name?: string; profile: Profile; progress: ProgressResponse | null;
}) {
  const [practised, setPractised] = useStoredSet(PRACTISED_KEY);
  const drills = recommendLessons(progress).filter((l) => practised.has(l.id)).length;
  return (
    <div className="mx-auto max-w-6xl space-y-16 px-5 pb-16 pt-8 sm:px-10 sm:pt-12">
      <header className="flex flex-wrap items-end justify-between gap-6">
        <div>
          <p className="font-mono text-xs text-faint">
            {new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
            {profile.level && <span className="ml-3 capitalize">{scenarioLabel(profile.level)}</span>}
          </p>
          <h1 className="display mt-3 text-[clamp(34px,4.6vw,52px)] leading-none">{greeting(name)}</h1>
        </div>
        <Telemetry progress={progress} goal={profile.daily_goal_mins} drills={drills} />
      </header>

      <section aria-labelledby="free-talk" className="space-y-6">
        <SectionHead index="01" id="free-talk" title="Free Talk" aside="Your topics, your level. Tap the water while you decide." />
        <FreeTalkCard profile={profile} />
      </section>

      <section aria-labelledby="sprint" className="space-y-6">
        <SectionHead index="02" id="sprint" title="Sprint and micro-lessons" aside="One minute on the spot, then three short drills drawn from your own calls." />
        <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <SprintCard profile={profile} />
          <Lessons progress={progress} practised={practised} setPractised={setPractised} />
        </div>
      </section>

      <Missions level={profile.level} />
      <RecentCalls progress={progress} />
    </div>
  );
}
