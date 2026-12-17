"use client";

import { ArrowLeft, Loader2, RotateCcw, Volume2, X } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Fragment, useEffect, useMemo, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { Label, SectionHead } from "@/components/Editorial";
import { useCachedResource } from "@/hooks/useCachedResource";
import { getReport, needsSignIn, speak } from "@/lib/api";
import { callHref, formatDuration, MISSIONS, MODE_LABEL, sessionTitle } from "@/lib/practice";
import type { CallReport, ReportMistake, ReportTurn, Scores } from "@/types/bolenglish";

const PILLARS: { key: keyof Omit<Scores, "overall" | "sentences">; label: string; hint: string }[] = [
  { key: "grammar", label: "Grammar", hint: "Tense, articles, prepositions" },
  { key: "fluency", label: "Fluency", hint: "Pace, fillers, pauses" },
  { key: "clarity", label: "Clarity", hint: "Mistakes that blur meaning" },
  { key: "vocabulary", label: "Vocabulary", hint: "Word choice, phrasing" },
];

interface Segment { text: string; ref: number | null }
interface Picked { turn: ReportTurn; mistake: ReportMistake }

/**
 * Split a sentence into plain text and flagged phrases. Each mistake's `original` is found (case-insensitive)
 * at its first unused position; mistakes whose wording isn't in the sentence are returned as `loose`.
 */
export function segmentTurn(said: string, mistakes: ReportMistake[]): { parts: Segment[]; loose: number[] } {
  const lower = said.toLowerCase();
  const spans: { start: number; end: number; ref: number }[] = [];
  const loose: number[] = [];
  mistakes.forEach((m, ref) => {
    const needle = m.original.trim().toLowerCase();
    if (!needle) { loose.push(ref); return; }
    let from = 0;
    for (;;) {
      const at = lower.indexOf(needle, from);
      if (at < 0) { loose.push(ref); return; }
      const end = at + needle.length;
      if (!spans.some((s) => at < s.end && end > s.start)) { spans.push({ start: at, end, ref }); return; }
      from = at + 1;
    }
  });
  spans.sort((a, b) => a.start - b.start);
  const parts: Segment[] = [];
  let pos = 0;
  for (const s of spans) {
    if (s.start > pos) parts.push({ text: said.slice(pos, s.start), ref: null });
    parts.push({ text: said.slice(s.start, s.end), ref: s.ref });
    pos = s.end;
  }
  if (pos < said.length) parts.push({ text: said.slice(pos), ref: null });
  return { parts, loose };
}

function Pillar({ label, hint, value }: { label: string; hint: string; value: number | null }) {
  return (
    <div className="bg-surface p-4" title={hint}>
      <Label>{label}</Label>
      <p className="mt-2 font-mono text-3xl tabular-nums text-ink">{value ?? "–"}</p>
      <div className="mt-3 h-[3px] overflow-hidden rounded-full bg-subtle">
        <div className="h-full rounded-full bg-accent" style={{ width: `${value ?? 0}%` }} />
      </div>
      <p className="mt-2 text-xs text-faint">{hint}</p>
    </div>
  );
}

function Scorecard({ r }: { r: CallReport }) {
  const c = r.call;
  const title = c.mode === "mission" ? MISSIONS.find((m) => m.scenario === c.scenario)?.title ?? "Mission"
    : sessionTitle(c.mode, c.scenario, c.topic);
  const stats = [
    { label: "Duration", value: formatDuration(c.duration_s) },
    { label: "Words / min", value: r.stats.avg_wpm ?? "–" },
    { label: "Fillers", value: r.stats.fillers },
    { label: "Notes", value: r.stats.mistakes },
  ];
  return (
    <section className="space-y-8 border-t border-hairline pt-5">
      <div>
        <p className="section-index mb-4">01 · Summary</p>
        <p className="font-mono text-xs text-faint">
          {new Date(c.started_at).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
          <span className="ml-3 text-accent">{MODE_LABEL[c.mode]}</span>
        </p>
        <h1 className="mt-3 display text-[clamp(34px,4.5vw,48px)] leading-[1.05] tracking-tight">{title}</h1>
      </div>
      <div className="grid gap-8 lg:grid-cols-[auto_minmax(0,1fr)] lg:items-end">
        <div className="flex items-end gap-3">
          <span className="font-mono text-[88px] leading-none tracking-tight tabular-nums">{r.scores.overall ?? "–"}</span>
          <span className="pb-3 font-mono text-sm text-faint">/ 100 overall</span>
        </div>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
          {stats.map((s) => (
            <div key={s.label} className="border-t border-hairline pt-2.5">
              <dt className="text-xs text-faint">{s.label}</dt>
              <dd className="mt-0.5 font-mono text-lg tabular-nums">{s.value}</dd>
            </div>
          ))}
        </dl>
      </div>
      <div>
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-hairline bg-hairline md:grid-cols-4">
          {PILLARS.map((p) => <Pillar key={p.key} label={p.label} hint={p.hint} value={r.scores[p.key]} />)}
        </div>
        <p className="mt-3 text-xs leading-relaxed text-faint">
          Scores come from {r.scores.sentences} analysed sentence{r.scores.sentences === 1 ? "" : "s"}: fewer and
          less serious mistakes per sentence, and a comfortable pace with few fillers, score higher.
        </p>
      </div>
    </section>
  );
}

function TurnBlock({ t, picked, onPick }: { t: ReportTurn; picked: Picked | null; onPick: (p: Picked) => void }) {
  const { parts, loose } = useMemo(() => segmentTurn(t.said, t.mistakes), [t]);
  return (
    <li className="border-b border-hairline py-6 last:border-0">
      <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-faint">You · {t.turn_no}</p>
      <p className="mt-2 text-[17px] leading-relaxed">
        {parts.map((p, i) => p.ref === null ? <Fragment key={i}>{p.text}</Fragment> : (
          <button key={i} type="button" onClick={() => onPick({ turn: t, mistake: t.mistakes[p.ref!] })}
                  aria-pressed={picked?.mistake === t.mistakes[p.ref]}
                  className={`flagged rounded-sm px-0.5 transition-colors hover:bg-correction-soft ${
                    picked?.mistake === t.mistakes[p.ref] ? "bg-correction-soft" : ""
                  }`}>
            {p.text}
          </button>
        ))}
      </p>
      {loose.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {loose.map((ref) => (
            <button key={ref} type="button" onClick={() => onPick({ turn: t, mistake: t.mistakes[ref] })}
                    className="rounded-full border border-correction/40 px-2.5 py-0.5 text-xs text-muted hover:text-ink">
              Also: {t.mistakes[ref].original || t.mistakes[ref].rule}
            </button>
          ))}
        </div>
      )}
      {t.mistakes.length === 0 && <p className="mt-1.5 text-xs text-accent">Clean sentence.</p>}
      {t.tutor_reply && (
        <p className="mt-4 border-l border-hairline pl-4 text-[15px] leading-relaxed text-muted">
          <span className="mr-2 font-mono text-[10px] uppercase tracking-[0.14em] text-faint">Tutor</span>{t.tutor_reply}
        </p>
      )}
    </li>
  );
}

function Inspector({ picked, onClose }: { picked: Picked | null; onClose?: () => void }) {
  if (!picked) {
    return (
      <div className="rounded-2xl border border-hairline bg-surface p-6">
        <Label className="text-accent">Hinglish Coach</Label>
        <p className="display mt-2 text-2xl">Tap an underline</p>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Click any underlined phrase in the transcript to see what to say instead, and why.
        </p>
      </div>
    );
  }
  const { turn, mistake: m } = picked;
  return (
    <div className="rounded-2xl border border-hairline bg-surface p-6">
      <div className="flex items-start justify-between gap-3">
        <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-accent">
          {m.rule || m.type.replace(/_/g, " ")}{m.impact === "high" ? " · could confuse" : ""}
        </p>
        {onClose && (
          <button type="button" onClick={onClose} aria-label="Close" className="-mr-2 -mt-2 rounded-md p-2 text-faint hover:text-ink">
            <X size={16} />
          </button>
        )}
      </div>
      <Label className="mt-5">What you said</Label>
      <p className="mt-1 text-lg text-muted line-through decoration-correction/70">{m.original}</p>
      <Label className="mt-4">Natural version</Label>
      <p className="mt-1 border-l-2 border-accent pl-3 text-lg text-ink">{m.corrected}</p>
      {turn.natural_version && (
        <p className="mt-3 text-sm leading-relaxed text-muted">Whole sentence: &ldquo;{turn.natural_version}&rdquo;</p>
      )}
      <Label className="mt-5">Hinglish tip</Label>
      <p className="mt-1.5 rounded-xl bg-subtle p-4 text-[15px] leading-relaxed">{m.explanation_hinglish}</p>
      <button type="button" onClick={() => speak(turn.natural_version || m.corrected, 0.9)}
              className="mt-5 flex h-10 w-full items-center justify-center gap-2 rounded-full bg-cta text-sm font-medium text-on-cta hover:opacity-90">
        <Volume2 size={15} /> Hear natural
      </button>
    </div>
  );
}

/** /report/[callId]: the post-call scorecard with a clickable transcript and the Hinglish coach. */
export function ReportView() {
  const router = useRouter();
  const { callId } = useParams<{ callId: string }>();
  // Finished calls are cached in the browser, so a scorecard opens instantly the second time.
  const res = useCachedResource<CallReport>(callId ? `report.${callId}` : null, () => getReport(callId),
                                            (r) => Boolean(r.call.ended_at));
  const report = res.data;
  const error = res.error && !needsSignIn(res.error) && !report ? res.error.message : null;
  useEffect(() => {
    if (needsSignIn(res.error)) router.replace(`/login?next=/report/${callId}`);
  }, [res.error, callId, router]);

  // The chosen phrase as (turn, position), so it survives the cached copy being replaced by fresh data.
  const [pickedKey, setPickedKey] = useState<{ turn: number; i: number } | null>(null);
  const [sheet, setSheet] = useState(false);
  const picked = useMemo<Picked | null>(() => {
    if (!report) return null;
    const turn = pickedKey ? report.turns.find((t) => t.turn_no === pickedKey.turn)
      : report.turns.find((t) => t.mistakes.length);
    const mistake = turn?.mistakes[pickedKey?.i ?? 0];
    return turn && mistake ? { turn, mistake } : null;
  }, [report, pickedKey]);

  const pick = (p: Picked) => {
    setPickedKey({ turn: p.turn.turn_no, i: p.turn.mistakes.indexOf(p.mistake) });
    setSheet(true);
  };
  const again = report ? callHref({
    mode: report.call.mode, scenario: report.call.scenario, level: report.call.level, topic: report.call.topic ?? undefined,
  }) : "/";

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl px-5 pb-16 pt-8 sm:px-10">
        <div className="mb-8 flex items-center justify-between gap-3">
          <Link href="/progress" className="flex items-center gap-1.5 text-sm text-muted hover:text-ink">
            <ArrowLeft size={14} /> Progress
          </Link>
          {report && (
            <Link href={again} className="flex h-9 items-center gap-2 rounded-full border border-hairline px-3.5 text-sm hover:bg-hover">
              <RotateCcw size={14} /> Practise again
            </Link>
          )}
        </div>

        {error && (
          <div className="pt-16 text-center">
            <p className="display text-3xl">Scorecard not found.</p>
            <p className="mt-2 text-sm text-muted">{error}</p>
          </div>
        )}
        {!report && !error && (
          <p className="flex items-center gap-2 pt-16 font-mono text-xs text-faint"><Loader2 size={14} className="animate-spin" /> loading scorecard</p>
        )}

        {report && (
          <>
            <Scorecard r={report} />
            {report.turns.length === 0 ? (
              <p className="pt-10 text-muted">No sentences were analysed in this call. Talk a little longer next time.</p>
            ) : (
              <div className="mt-14 space-y-6">
              <SectionHead index="02" title="Review" aside="The full verbatim transcript. Underlined phrases were logged silently during the call." />
              <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_360px]">
                <section aria-label="Transcript">
                  <ol>
                    {report.turns.map((t) => <TurnBlock key={t.turn_no} t={t} picked={picked} onPick={pick} />)}
                  </ol>
                  {report.repeated.length > 0 && (
                    <div className="mt-8 rounded-2xl border border-hairline p-5">
                      <p className="text-sm font-medium">Your tutor reminded you out loud</p>
                      {report.repeated.map((r, i) => (
                        <p key={i} className="mt-2 text-sm">
                          <span className="text-muted line-through decoration-correction/70">{r.original}</span>
                          <span className="mx-2 text-faint">→</span><span className="text-accent">{r.corrected}</span>
                        </p>
                      ))}
                    </div>
                  )}
                </section>
                <aside className="hidden lg:block">
                  <div className="sticky top-8"><Inspector picked={picked} /></div>
                </aside>
              </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Phones: the inspector opens as a bottom sheet when a phrase is tapped. */}
      {sheet && picked && (
        <div className="fixed inset-x-0 bottom-16 z-30 p-3 lg:hidden">
          <div className="animate-card-in max-h-[70vh] overflow-y-auto rounded-2xl shadow-[var(--shadow)]">
            <Inspector picked={picked} onClose={() => setSheet(false)} />
          </div>
        </div>
      )}
    </AppShell>
  );
}
