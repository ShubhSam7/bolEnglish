"use client";

import { ArrowRight, Check, ChevronRight, Flame, Phone, Settings2, Shuffle, Target, Timer, Volume2, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useStoredSet } from "@/hooks/useBrowserState";
import { scenarioLabel, speak } from "@/lib/api";
import {
  callHref, formatDuration, greeting, LEVELS, MISSIONS, MODE_LABEL, recommendLessons, sessionTitle, sprintPrompts,
  type Lesson,
} from "@/lib/practice";
import type { Level, Profile, ProgressResponse } from "@/types/bolenglish";

const PRACTISED_KEY = "bol.lessons.practised";

function Telemetry({ progress, goal }: { progress: ProgressResponse | null; goal: number }) {
  // Until progress arrives, show placeholders rather than a misleading "0-day streak".
  const loading = progress === null;
  const streak = progress?.streak_days ?? 0;
  const today = progress?.today_minutes ?? 0;
  const pct = loading ? 0 : Math.min(100, Math.round((today / goal) * 100));
  return (
    <div className="flex flex-wrap items-center gap-x-8 gap-y-3 font-mono text-sm">
      <span className="flex items-center gap-2" title="Days in a row with at least one analysed sentence">
        <Flame size={16} strokeWidth={1.75} className={streak > 0 ? "text-accent" : "text-faint"} />
        <span className="tabular-nums text-ink">{loading ? "–" : streak}-day streak</span>
      </span>
      <span className="flex items-center gap-3" title="Minutes spoken on calls today">
        <span className="tabular-nums text-muted">
          <span className="text-ink">{loading ? "–" : today % 1 === 0 ? today : today.toFixed(1)}</span> / {goal} min
        </span>
        <span className="h-1 w-28 overflow-hidden rounded-full bg-subtle" role="progressbar" aria-valuenow={pct}
              aria-valuemin={0} aria-valuemax={100} aria-label="Daily goal">
          <span className="block h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
        </span>
      </span>
    </div>
  );
}

function FreeTalkCard({ profile }: { profile: Profile }) {
  const [topic, setTopic] = useState<string | null>(null);
  const [level, setLevel] = useState<Level>(profile.level);
  return (
    <section className="flex flex-col rounded-2xl border border-hairline bg-surface p-6 sm:p-8 lg:col-span-2">
      <div className="flex items-center justify-between">
        <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-faint">Free talk</p>
        <Link href="/onboarding" className="flex items-center gap-1 text-xs text-faint hover:text-ink">
          <Settings2 size={13} /> Edit topics
        </Link>
      </div>
      <h2 className="mt-3 font-serif text-[40px] leading-[1.05] tracking-tight">Just talk. We&rsquo;ll take notes.</h2>
      <p className="mt-2 max-w-md text-[15px] text-muted">
        Pick a topic to start with, or let the conversation wander. Mistakes are logged quietly for your scorecard.
      </p>

      <div className="mt-6 flex flex-wrap gap-2" role="group" aria-label="Focus topic">
        {profile.topics.map((t) => (
          <button key={t} type="button" aria-pressed={topic === t} onClick={() => setTopic(topic === t ? null : t)}
                  className={`h-9 rounded-full border px-3.5 text-sm transition-colors ${
                    topic === t ? "border-accent bg-accent-soft text-ink" : "border-hairline text-muted hover:text-ink"
                  }`}>
            {t}
          </button>
        ))}
      </div>

      <div className="mt-auto flex flex-wrap items-center justify-between gap-4 pt-8">
        <div className="flex rounded-full border border-hairline p-0.5" role="radiogroup" aria-label="Level">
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
              className="flex h-12 items-center gap-2 rounded-lg bg-accent px-6 text-sm font-medium text-on-accent hover:opacity-90">
          <Phone size={16} strokeWidth={1.75} /> Start voice call
        </Link>
      </div>
    </section>
  );
}

function SprintCard({ profile }: { profile: Profile }) {
  const prompts = sprintPrompts(profile.topics);
  // Start from a prompt chosen by the date, so the card is stable on reload but changes daily.
  const [i, setI] = useState(() => Math.floor(Date.now() / 86_400_000) % prompts.length);
  const cur = prompts[i % prompts.length];
  const shuffle = () => setI((n) => (n + 1 + Math.floor(Math.random() * (prompts.length - 1))) % prompts.length);
  return (
    <section className="flex flex-col rounded-2xl border border-hairline bg-surface p-6 sm:p-8">
      <div className="flex items-center justify-between">
        <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-faint">Impromptu sprint</p>
        <span className="flex items-center gap-1.5 font-mono text-sm tabular-nums text-accent">
          <Timer size={15} strokeWidth={1.75} /> 0:60
        </span>
      </div>
      <p className="mt-4 text-xs text-faint">{cur.topic}</p>
      <p className="mt-1 font-serif text-[28px] leading-[1.15]">{cur.prompt}</p>
      <div className="mt-auto flex items-center gap-2 pt-8">
        <button type="button" onClick={shuffle} disabled={prompts.length < 2} aria-label="Another prompt"
                className="flex h-11 w-11 items-center justify-center rounded-lg border border-hairline text-muted hover:text-ink disabled:opacity-40">
          <Shuffle size={16} />
        </button>
        <Link href={callHref({ mode: "sprint", level: profile.level, topic: cur.topic, prompt: cur.prompt })}
              className="flex h-11 flex-1 items-center justify-center gap-2 rounded-lg border border-hairline-strong text-sm font-medium hover:bg-hover">
          Start 60-second sprint <ArrowRight size={15} />
        </Link>
      </div>
    </section>
  );
}

function LessonDrawer({ lesson, practised, onPractised, onClose }: {
  lesson: Lesson; practised: boolean; onPractised: (on: boolean) => void; onClose: () => void;
}) {
  return (
    <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label={lesson.title}>
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 bg-black/40" />
      <aside className="animate-drawer-in absolute inset-x-0 bottom-0 max-h-[85vh] overflow-y-auto rounded-t-2xl border-t border-hairline bg-surface p-6 sm:inset-y-0 sm:left-auto sm:right-0 sm:max-h-none sm:w-[420px] sm:rounded-none sm:border-l sm:border-t-0 sm:p-8">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-accent">{lesson.kind}</p>
            <h2 className="mt-2 font-serif text-3xl leading-tight">{lesson.title}</h2>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-md p-2 text-faint hover:text-ink">
            <X size={18} />
          </button>
        </div>

        <div className="mt-8 space-y-5">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-faint">Avoid</p>
            <p className="mt-1.5 text-lg text-muted line-through decoration-correction/70">{lesson.avoid}</p>
          </div>
          <div className="border-l-2 border-accent pl-4">
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-faint">Natural</p>
            <p className="mt-1.5 text-lg text-ink">{lesson.natural}</p>
          </div>
          <p className="rounded-xl bg-subtle p-4 text-[15px] leading-relaxed text-ink">{lesson.explanation}</p>
        </div>

        <div className="mt-8 flex gap-2">
          <button type="button" onClick={() => speak(lesson.natural, 0.9)}
                  className="flex h-11 flex-1 items-center justify-center gap-2 rounded-lg border border-hairline-strong text-sm hover:bg-hover">
            <Volume2 size={16} /> Listen
          </button>
          <button type="button" onClick={() => onPractised(!practised)} aria-pressed={practised}
                  className={`flex h-11 flex-1 items-center justify-center gap-2 rounded-lg text-sm font-medium ${
                    practised ? "border border-accent bg-accent-soft text-ink" : "bg-accent text-on-accent hover:opacity-90"
                  }`}>
            <Check size={16} /> {practised ? "Practised" : "Mark practised"}
          </button>
        </div>
        <p className="mt-4 text-xs text-faint">
          Say the natural version out loud three times. {lesson.source === "yours"
            ? "This one comes from your own recent calls." : "A common one for Hindi speakers."}
        </p>
      </aside>
    </div>
  );
}

function Lessons({ progress }: { progress: ProgressResponse | null }) {
  const lessons = recommendLessons(progress);
  const [practised, setPractised] = useStoredSet(PRACTISED_KEY);
  const [open, setOpen] = useState<Lesson | null>(null);
  return (
    <section aria-labelledby="lessons">
      <div className="flex items-baseline justify-between">
        <h2 id="lessons" className="font-serif text-3xl">Micro-lessons for you</h2>
        <span className="font-mono text-xs text-faint">{lessons.filter((l) => practised.has(l.id)).length}/3 practised</span>
      </div>
      <div className="mt-5 grid gap-4 md:grid-cols-3">
        {lessons.map((l) => (
          <button key={l.id} type="button" onClick={() => setOpen(l)}
                  className="group flex flex-col rounded-2xl border border-hairline bg-surface p-5 text-left transition-colors hover:border-hairline-strong">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-accent">{l.kind}</span>
              {practised.has(l.id)
                ? <Check size={15} className="text-accent" aria-label="Practised" />
                : <span className="font-mono text-[10px] text-faint">{l.source === "yours" ? "from your calls" : "starter"}</span>}
            </div>
            <p className="mt-3 font-medium">{l.title}</p>
            <p className="mt-2 line-clamp-1 text-sm text-muted line-through decoration-correction/60">{l.avoid}</p>
            <p className="line-clamp-2 text-sm text-ink">{l.natural}</p>
            <span className="mt-4 flex items-center gap-1 text-xs text-faint group-hover:text-ink">
              Open drill <ChevronRight size={13} />
            </span>
          </button>
        ))}
      </div>
      {open && <LessonDrawer lesson={open} practised={practised.has(open.id)}
                             onPractised={(on) => setPractised(open.id, on)} onClose={() => setOpen(null)} />}
    </section>
  );
}

function Missions({ level }: { level: Level }) {
  return (
    <section aria-labelledby="missions">
      <h2 id="missions" className="font-serif text-3xl">Roleplay missions</h2>
      <div className="mt-5 grid gap-4 md:grid-cols-3">
        {MISSIONS.map((m) => (
          <article key={m.scenario} className="flex flex-col rounded-2xl border border-hairline bg-surface p-5">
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
                    className="flex h-10 items-center justify-center gap-2 rounded-lg border border-hairline text-sm transition-colors hover:border-hairline-strong hover:bg-hover">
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
  const calls = progress?.recent_calls.slice(0, 4) ?? [];
  if (!calls.length) return null;
  return (
    <section aria-labelledby="recent">
      <div className="flex items-baseline justify-between">
        <h2 id="recent" className="font-serif text-3xl">Recent calls</h2>
        <Link href="/progress" className="text-sm text-muted hover:text-ink">All progress</Link>
      </div>
      <ul className="mt-4 divide-y divide-hairline border-y border-hairline">
        {calls.map((c) => (
          <li key={c.id}>
            <Link href={`/report/${c.id}`} className="flex items-center gap-4 py-3.5 text-sm hover:bg-hover">
              <span className="w-12 font-mono text-lg tabular-nums text-ink">{c.overall_score ?? "–"}</span>
              <span className="min-w-0 flex-1 truncate">{sessionTitle(c.mode, c.scenario, c.topic)}</span>
              <span className="hidden font-mono text-xs text-faint sm:inline">{MODE_LABEL[c.mode]}</span>
              <span className="font-mono text-xs tabular-nums text-faint">{formatDuration(c.duration_s)}</span>
              <ChevronRight size={15} className="text-faint" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The signed-in home: today's numbers, ways to practise, lessons from your own mistakes, missions. */
export function PracticeHub({ name, profile, progress }: {
  name?: string; profile: Profile; progress: ProgressResponse | null;
}) {
  return (
    <div className="mx-auto max-w-6xl space-y-14 px-5 pb-16 pt-8 sm:px-10 sm:pt-12">
      <header className="space-y-5">
        <p className="font-mono text-xs text-faint">
          {new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
          {profile.level && <span className="ml-3 capitalize">{scenarioLabel(profile.level)}</span>}
        </p>
        <h1 className="font-serif text-[clamp(40px,5.5vw,60px)] leading-none tracking-tight">{greeting(name)}</h1>
        <Telemetry progress={progress} goal={profile.daily_goal_mins} />
      </header>

      <div className="grid gap-4 lg:grid-cols-3">
        <FreeTalkCard profile={profile} />
        <SprintCard profile={profile} />
      </div>

      <Lessons progress={progress} />
      <Missions level={profile.level} />
      <RecentCalls progress={progress} />
    </div>
  );
}
