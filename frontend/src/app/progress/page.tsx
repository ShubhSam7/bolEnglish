"use client";

import { ArrowLeft, Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { getProgress, scenarioLabel } from "@/lib/api";
import type { CallTrend, MistakePattern, PatternTrend, ProgressResponse } from "@/types/bolenglish";

const TREND: Record<PatternTrend, { label: string; cls: string }> = {
  improving: { label: "improving", cls: "border-emerald-400/25 text-emerald-300" },
  steady: { label: "fewer this week", cls: "border-hairline-strong text-zinc-300" },
  still_frequent: { label: "still frequent", cls: "border-amber-400/25 text-amber-300/90" },
  new: { label: "new this week", cls: "border-hairline-strong text-muted" },
};

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border border-hairline bg-surface px-4 py-3.5">
      <p className="font-mono text-2xl tabular-nums">{value}</p>
      <p className="mt-1 font-mono text-[10px] uppercase tracking-widest text-faint">{label}</p>
    </div>
  );
}

/** Tiny bar chart: one bar per call, oldest left. No gradients, hairline baseline. */
function Bars({ values, label, unit }: { values: (number | null)[]; label: string; unit?: string }) {
  const nums = values.filter((v): v is number => v !== null);
  const max = Math.max(1, ...nums);
  const last = nums.at(-1);
  return (
    <div className="rounded-xl border border-hairline bg-surface p-4">
      <div className="flex items-baseline justify-between">
        <p className="text-sm text-muted">{label}</p>
        <p className="font-mono text-sm tabular-nums">{last ?? "–"}{last !== undefined && unit ? ` ${unit}` : ""}</p>
      </div>
      <div className="mt-4 flex h-20 items-end gap-1.5 border-b border-hairline">
        {values.map((v, i) => (
          <div key={i} title={v === null ? "no data" : `${v}${unit ? ` ${unit}` : ""}`}
               className={`flex-1 rounded-t-sm ${i === values.length - 1 ? "bg-ink/80" : "bg-white/20"}`}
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
          <span className="text-rose-300/80 line-through decoration-rose-400/50">{p.original}</span>
          <span className="mx-1.5 text-faint">→</span>
          <span className="text-emerald-300">{p.corrected}</span>
        </p>
        <span className={`rounded border px-1.5 font-mono text-[10px] uppercase ${t.cls}`}>{t.label}</span>
      </div>
      <p className="text-[13px] text-muted">{p.explanation}</p>
      <p className="font-mono text-[11px] text-faint">
        {p.count}× in {p.calls} call{p.calls === 1 ? "" : "s"} · last 7 days {p.recent} · before {p.earlier}
        {p.rule ? ` · ${p.rule}` : ""}
      </p>
    </li>
  );
}

function CallRow({ c }: { c: CallTrend }) {
  const d = new Date(c.started_at);
  const perSentence = c.sentences ? (c.mistakes / c.sentences).toFixed(1) : "–";
  return (
    <tr className="border-b border-hairline last:border-0">
      <td className="py-2.5 pr-3 font-mono text-xs text-faint">
        {d.toLocaleDateString(undefined, { day: "numeric", month: "short" })} {d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
      </td>
      <td className="py-2.5 pr-3 text-sm capitalize text-muted">{scenarioLabel(c.scenario)}</td>
      <td className="py-2.5 pr-3 text-right font-mono text-sm tabular-nums">{c.sentences}</td>
      <td className="py-2.5 pr-3 text-right font-mono text-sm tabular-nums">{perSentence}</td>
      <td className="py-2.5 text-right font-mono text-sm tabular-nums">{c.avg_wpm ?? "–"}</td>
    </tr>
  );
}

export default function ProgressPage() {
  const router = useRouter();
  const [data, setData] = useState<ProgressResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getProgress().then(setData).catch((e) => {
      if (String(e.message).toLowerCase().includes("sign in")) router.replace("/login?next=/progress");
      else setError(e.message);
    });
  }, [router]);

  const calls = data?.per_call ?? [];
  return (
    <div className="scroll-quiet h-screen overflow-y-auto">
      <div className="mx-auto max-w-3xl px-5 pb-16 pt-6">
        <Link href="/" className="inline-flex h-9 items-center gap-1.5 rounded-full border border-hairline bg-white/[0.03] px-3.5 text-sm text-muted transition-colors hover:text-ink">
          <ArrowLeft size={14} /> Call
        </Link>
        <h1 className="mt-8 text-2xl font-medium">Your progress</h1>
        <p className="mt-1 text-sm text-muted">Last {data?.days ?? 30} days{data ? ` · ${data.user.name}` : ""}</p>

        {error && <p className="mt-8 text-sm text-rose-300/90">{error}</p>}
        {!data && !error && (
          <p className="mt-10 flex items-center gap-2 font-mono text-xs text-faint"><Loader2 size={14} className="animate-spin" /> loading</p>
        )}

        {data && data.calls === 0 && (
          <div className="mt-12 rounded-xl border border-hairline bg-surface p-8 text-center">
            <p className="text-sm">No calls yet.</p>
            <p className="mt-1 text-sm text-muted">Have a practice call; your mistakes and speaking speed will show up here.</p>
          </div>
        )}

        {data && data.calls > 0 && (
          <>
            <div className="mt-8 grid grid-cols-3 gap-3">
              <Stat label="Calls" value={data.calls} />
              <Stat label="Sentences" value={data.sentences} />
              <Stat label="Mistakes" value={data.mistakes_total} />
            </div>

            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Bars label="Mistakes per sentence"
                    values={calls.map((c) => (c.sentences ? Math.round((c.mistakes / c.sentences) * 10) / 10 : null))} />
              <Bars label="Speaking speed" unit="wpm" values={calls.map((c) => c.avg_wpm)} />
            </div>

            <section className="mt-10">
              <h2 className="text-sm font-medium">Recurring mistakes</h2>
              <p className="mt-1 text-xs text-faint">Grouped by pattern, most frequent first. “Improving” = none in the last 7 days.</p>
              {data.patterns.length === 0
                ? <p className="mt-4 text-sm text-muted">No mistakes recorded. Impressive.</p>
                : <ul className="mt-2">{data.patterns.slice(0, 12).map((p, i) => <PatternRow key={i} p={p} />)}</ul>}
            </section>

            <section className="mt-10">
              <h2 className="text-sm font-medium">Calls</h2>
              <table className="mt-3 w-full">
                <thead>
                  <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-widest text-faint">
                    <th className="pb-2 text-left font-normal">When</th>
                    <th className="pb-2 text-left font-normal">Scenario</th>
                    <th className="pb-2 text-right font-normal">Sentences</th>
                    <th className="pb-2 text-right font-normal">Mistakes / sentence</th>
                    <th className="pb-2 text-right font-normal">WPM</th>
                  </tr>
                </thead>
                <tbody>{[...calls].reverse().map((c) => <CallRow key={c.call_id} c={c} />)}</tbody>
              </table>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
