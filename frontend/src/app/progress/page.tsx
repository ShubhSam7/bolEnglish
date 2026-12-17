"use client";

import { ChevronRight, Flame, Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/AppShell";
import { SectionHead } from "@/components/Editorial";
import { useCachedResource } from "@/hooks/useCachedResource";
import { getProgress, needsSignIn } from "@/lib/api";
import { formatDuration, MODE_LABEL, sessionTitle } from "@/lib/practice";
import type { CallTrend, MistakePattern, PatternTrend, ProgressResponse, RecentCall } from "@/types/bolenglish";

const TREND: Record<PatternTrend, { label: string; cls: string }> = {
  improving: { label: "improving", cls: "border-accent/50 text-accent" },
  steady: { label: "fewer this week", cls: "border-hairline-strong text-muted" },
  still_frequent: { label: "still frequent", cls: "border-correction/50 text-correction" },
  new: { label: "new this week", cls: "border-hairline-strong text-faint" },
};

function Stat({ label, value, accent = false }: { label: string; value: string | number; accent?: boolean }) {
  return (
    <div className="border-t border-hairline pt-3">
      <p className={`font-mono text-3xl tabular-nums ${accent ? "text-accent" : ""}`}>{value}</p>
      <p className="mt-1 text-xs text-faint">{label}</p>
    </div>
  );
}

/** Tiny bar chart: one bar per call, oldest left; the latest bar in the accent colour. */
function Bars({ values, label, unit }: { values: (number | null)[]; label: string; unit?: string }) {
  const nums = values.filter((v): v is number => v !== null);
  const max = Math.max(1, ...nums);
  const last = nums.at(-1);
  return (
    <div className="rounded-2xl border border-hairline bg-surface p-5">
      <div className="flex items-baseline justify-between">
        <p className="text-sm text-muted">{label}</p>
        <p className="font-mono text-sm tabular-nums">{last ?? "–"}{last !== undefined && unit ? ` ${unit}` : ""}</p>
      </div>
      <div className="mt-4 flex h-20 items-end gap-1.5 border-b border-hairline">
        {values.map((v, i) => (
          <div key={i} title={v === null ? "no data" : `${v}${unit ? ` ${unit}` : ""}`}
               className={`flex-1 rounded-t-sm ${i === values.length - 1 ? "bg-accent" : "bg-hairline-strong"}`}
               style={{ height: v === null ? 2 : `${Math.max(4, (v / max) * 100)}%` }} />
        ))}
      </div>
      <p className="mt-2 font-mono text-[10px] text-faint">{values.length} call{values.length === 1 ? "" : "s"}, oldest → latest</p>
    </div>
  );
}

function PatternRow({ p }: { p: MistakePattern }) {
  const t = TREND[p.trend];
  return (
    <li className="space-y-1.5 border-b border-hairline py-4 last:border-0">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-[15px]">
          <span className="text-muted line-through decoration-correction/70">{p.original}</span>
          <span className="mx-2 text-faint">→</span>
          <span className="text-ink">{p.corrected}</span>
        </p>
        <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wide ${t.cls}`}>{t.label}</span>
      </div>
      <p className="text-[13px] leading-relaxed text-muted">{p.explanation}</p>
      <p className="font-mono text-[11px] text-faint">
        {p.count}× in {p.calls} call{p.calls === 1 ? "" : "s"} · last 7 days {p.recent} · before {p.earlier}
        {p.rule ? ` · ${p.rule}` : ""}
      </p>
    </li>
  );
}

function CallRow({ c, recent }: { c: CallTrend; recent?: RecentCall }) {
  const d = new Date(c.started_at);
  const perSentence = c.sentences ? (c.mistakes / c.sentences).toFixed(1) : "–";
  const mode = recent?.mode ?? "free";
  return (
    <li>
      <Link href={`/report/${c.call_id}`} className="grid grid-cols-[3rem_minmax(0,1fr)_auto] items-center gap-4 py-3.5 hover:bg-hover sm:grid-cols-[3rem_minmax(0,1fr)_6rem_5rem_5rem_auto]">
        <span className="font-mono text-lg tabular-nums">{recent?.overall_score ?? "–"}</span>
        <span className="min-w-0">
          <span className="block truncate text-sm">{sessionTitle(mode, c.scenario, recent?.topic ?? null)}</span>
          <span className="block font-mono text-[11px] text-faint">
            {d.toLocaleDateString(undefined, { day: "numeric", month: "short" })} · {d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
            {recent ? ` · ${formatDuration(recent.duration_s)}` : ""}
          </span>
        </span>
        <span className="hidden font-mono text-xs text-faint sm:block">{MODE_LABEL[mode]}</span>
        <span className="hidden text-right font-mono text-sm tabular-nums text-muted sm:block" title="Mistakes per sentence">{perSentence}</span>
        <span className="hidden text-right font-mono text-sm tabular-nums text-muted sm:block" title="Words per minute">{c.avg_wpm ?? "–"}</span>
        <ChevronRight size={15} className="text-faint" />
      </Link>
    </li>
  );
}

/** Seven dots, oldest first: filled = a day with practice. */
function WeekDots({ days }: { days: boolean[] }) {
  const today = new Date();
  return (
    <div className="flex items-end gap-2.5" aria-label="Practice in the last 7 days">
      {days.map((on, i) => {
        const d = new Date(today);
        d.setDate(today.getDate() - (days.length - 1 - i));
        return (
          <div key={i} className="flex flex-col items-center gap-1.5">
            <span title={d.toDateString()}
                  className={`h-3.5 w-3.5 rounded-full border ${on ? "border-accent bg-accent" : "border-hairline-strong"} ${
                    i === days.length - 1 ? "ring-2 ring-accent-soft ring-offset-2 ring-offset-[var(--bg)]" : ""
                  }`} />
            <span className="font-mono text-[10px] text-faint">{d.toLocaleDateString(undefined, { weekday: "narrow" })}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function ProgressPage() {
  const router = useRouter();
  const res = useCachedResource<ProgressResponse>("progress", getProgress);
  const data = res.data;
  const error = res.error && !needsSignIn(res.error) && !data ? res.error.message : null;
  useEffect(() => {
    if (needsSignIn(res.error)) router.replace("/login?next=/progress");
  }, [res.error, router]);

  const calls = data?.per_call ?? [];
  const recentById = new Map((data?.recent_calls ?? []).map((r) => [r.id, r]));

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl px-5 pb-16 pt-8 sm:px-10 sm:pt-12">
        <h1 className="display text-[clamp(36px,5vw,52px)] leading-none">Your progress</h1>
        <p className="mt-3 text-sm text-muted">Last {data?.days ?? 30} days{data ? ` · ${data.user.name}` : ""}</p>

        {error && <p className="mt-8 text-sm text-correction">{error}</p>}
        {!data && !error && (
          <p className="mt-10 flex items-center gap-2 font-mono text-xs text-faint"><Loader2 size={14} className="animate-spin" /> loading</p>
        )}

        {data && (
          <div className="mt-10 space-y-6">
          <SectionHead index="01" title="This week"
                       aside={data.active_days_7d ? <WeekDots days={data.active_days_7d} /> : undefined} />
          <div className="grid grid-cols-2 gap-x-6 gap-y-6 sm:grid-cols-4">
            <div className="border-t border-hairline pt-3">
              <p className="flex items-center gap-2 font-mono text-3xl tabular-nums">
                <Flame size={22} strokeWidth={1.75} className={data.streak_days ? "text-accent" : "text-faint"} />{data.streak_days}
              </p>
              <p className="mt-1 text-xs text-faint">day streak</p>
            </div>
            <Stat label="Calls" value={data.calls} />
            <Stat label="Sentences" value={data.sentences} />
            <Stat label="Mistakes logged" value={data.mistakes_total} />
          </div>
          </div>
        )}

        {data && data.calls === 0 && (
          <div className="mt-12 rounded-2xl border border-hairline bg-surface p-8 text-center">
            <p className="display text-2xl">No calls yet.</p>
            <p className="mt-2 text-sm text-muted">Have a practice call; your mistakes and speaking speed will show up here.</p>
            <Link href="/" className="mt-5 inline-flex h-10 items-center rounded-full bg-cta px-5 text-sm font-medium text-on-cta">Go practise</Link>
          </div>
        )}

        {data && data.calls > 0 && (
          <>
            <div className="mt-14 space-y-6">
            <SectionHead index="02" title="Trends" aside="One bar per call, oldest first." />
            <div className="grid gap-4 sm:grid-cols-2">
              <Bars label="Mistakes per sentence"
                    values={calls.map((c) => (c.sentences ? Math.round((c.mistakes / c.sentences) * 10) / 10 : null))} />
              <Bars label="Speaking speed" unit="wpm" values={calls.map((c) => c.avg_wpm)} />
            </div>
            </div>

            <section className="mt-14 space-y-2">
              <SectionHead index="03" title="Recurring patterns" aside={<>Grouped by pattern, most frequent first. &ldquo;Improving&rdquo; = none in the last 7 days.</>} />
              {data.patterns.length === 0
                ? <p className="mt-4 text-sm text-muted">No mistakes recorded. Impressive.</p>
                : <ul className="mt-2">{data.patterns.slice(0, 12).map((p, i) => <PatternRow key={i} p={p} />)}</ul>}
            </section>

            <section className="mt-14 space-y-4">
              <SectionHead index="04" title="All calls" aside="Score, session and date; open any call for its full scorecard." />
              <ul className=" divide-y divide-hairline border-y border-hairline">
                {[...calls].reverse().map((c) => <CallRow key={c.call_id} c={c} recent={recentById.get(c.call_id)} />)}
              </ul>
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}
