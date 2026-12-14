"use client";

import { PanelRightClose, PanelRightOpen } from "lucide-react";

import { MistakeRow } from "@/components/MistakeRow";
import type { CallSummary, FeedbackCard } from "@/types/bolenglish";

export interface Telemetry {
  wpm: number | null;
  fillers: number;
  corrections: number;
}

interface Props {
  open: boolean;
  onToggle: () => void;
  inCall: boolean;
  cards: FeedbackCard[];
  summary: CallSummary | null;
  telemetry: Telemetry;
  feedbackErrors: number;
}

function Stat({ label, value, vertical = false }: { label: string; value: string | number; vertical?: boolean }) {
  return (
    <div className={vertical ? "flex flex-col items-center gap-0.5" : "flex flex-col"}>
      <span className="font-mono text-lg leading-none tabular-nums text-ink">{value}</span>
      <span className="font-mono text-[10px] uppercase tracking-widest text-faint">{label}</span>
    </div>
  );
}

function SummaryBlock({ s }: { s: CallSummary }) {
  const fixes = s.sentences.filter((x) => !x.ok);
  return (
    <section className="space-y-5 border-b border-hairline pb-6">
      <div>
        <h3 className="font-mono text-[11px] uppercase tracking-widest text-faint">Call summary</h3>
        <p className="mt-1 text-sm text-muted">
          {s.turns === 0 ? "No turns were analysed. Talk a little longer next time."
            : `${s.turns} sentence${s.turns === 1 ? "" : "s"} analysed${s.fluency ? ` · ${s.fluency.self_corrections} self-corrections` : ""}.`}
        </p>
      </div>
      {s.top_mistakes.length > 0 && (
        <div className="space-y-3">
          <h4 className="text-sm font-medium">Top things to fix</h4>
          {s.top_mistakes.map((m, i) => <MistakeRow key={`${m.original}-${i}`} m={m} count={m.count} />)}
          {s.other_mistakes > 0 && <p className="text-xs text-faint">+ {s.other_mistakes} smaller ones</p>}
        </div>
      )}
      {s.repeated.length > 0 && (
        <div className="space-y-1.5">
          <h4 className="text-sm font-medium">Your tutor reminded you</h4>
          {s.repeated.map((r, i) => (
            <p key={i} className="text-sm"><span className="text-muted">“{r.original}”</span>
              <span className="mx-1.5 text-faint">→</span><span className="text-emerald-300">{r.corrected}</span></p>
          ))}
        </div>
      )}
      {fixes.length > 0 && (
        <div className="space-y-2.5">
          <h4 className="text-sm font-medium">Say it naturally</h4>
          {fixes.map((x, i) => (
            <div key={i} className="text-sm">
              <p className="text-faint">“{x.said}”</p>
              <p className="text-zinc-200">{x.natural}</p>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function Card({ c }: { c: FeedbackCard }) {
  return (
    <article className="animate-card-in space-y-3 rounded-xl border border-hairline bg-surface p-4">
      <div className="flex items-baseline justify-between gap-3">
        <p className="line-clamp-2 text-sm text-muted">“{c.verbatim || c.transcript}”</p>
        <span className="shrink-0 font-mono text-[10px] text-faint">#{c.turn}</span>
      </div>
      {c.top.length === 0 ? (
        <p className="text-sm text-emerald-300">Clean sentence.</p>
      ) : (
        <>
          {c.top.map((m, i) => <MistakeRow key={i} m={m} />)}
          {c.mistakes.length > c.top.length && (
            <p className="text-xs text-faint">+ {c.mistakes.length - c.top.length} more in the summary</p>
          )}
          <p className="border-t border-hairline pt-2.5 text-sm text-zinc-200">
            <span className="mr-1.5 font-mono text-[10px] uppercase tracking-widest text-faint">Natural</span>
            {c.natural_version}
          </p>
        </>
      )}
      {c.fluency && (
        <p className="font-mono text-[11px] text-faint">
          {c.fluency.words_per_minute} wpm · {c.fluency.fillers} fillers · {c.fluency.pause_count} pauses
        </p>
      )}
    </article>
  );
}

/**
 * Full-height right panel. During a call it stays collapsed to a slim rail (telemetry only), so
 * corrections never pull attention from the conversation; it opens with the summary at the end.
 */
export function FeedbackSidebar({ open, onToggle, inCall, cards, summary, telemetry, feedbackErrors }: Props) {
  const wpm = telemetry.wpm ?? "–";

  return (
    <>
      {/* Collapsed rail (lg+) */}
      {!open && (
        <aside className="hidden h-screen w-16 shrink-0 flex-col items-center gap-7 border-l border-hairline bg-surface/60 py-5 lg:flex">
          <button type="button" onClick={onToggle} aria-label="Open feedback"
                  className="rounded-md p-1.5 text-faint transition-colors hover:bg-white/[0.05] hover:text-ink">
            <PanelRightOpen size={18} strokeWidth={1.75} />
          </button>
          <Stat label="wpm" value={wpm} vertical />
          <Stat label="fill" value={telemetry.fillers} vertical />
          <Stat label="fix" value={telemetry.corrections} vertical />
        </aside>
      )}

      {/* Small screens: floating chip when collapsed */}
      {!open && (
        <button type="button" onClick={onToggle}
                className="absolute right-4 top-5 z-20 flex h-9 items-center gap-2 rounded-full border border-hairline bg-white/[0.03] px-3 font-mono text-xs text-muted backdrop-blur-xl lg:hidden">
          <PanelRightOpen size={14} /> {telemetry.corrections} fixes
        </button>
      )}

      {open && (
        <aside className="fixed inset-y-0 right-0 z-30 flex h-screen w-full max-w-[380px] shrink-0 flex-col border-l border-hairline bg-surface lg:static lg:z-auto lg:w-[380px]">
          <header className="border-b border-hairline px-5 pb-4 pt-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-medium">Feedback</h2>
              <button type="button" onClick={onToggle} aria-label="Collapse feedback"
                      className="rounded-md p-1.5 text-faint transition-colors hover:bg-white/[0.05] hover:text-ink">
                <PanelRightClose size={18} strokeWidth={1.75} />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <Stat label="WPM" value={wpm} />
              <Stat label="Fillers" value={telemetry.fillers} />
              <Stat label="Corrections" value={telemetry.corrections} />
            </div>
            {inCall && (
              <p className="mt-4 text-xs text-faint">
                Your tutor corrects you by voice. These notes are for after the call; you can close this panel.
              </p>
            )}
          </header>

          <div className="scroll-quiet flex-1 space-y-4 overflow-y-auto px-5 py-5">
            {summary && <SummaryBlock s={summary} />}
            {cards.length === 0 && !summary ? (
              <div className="pt-16 text-center">
                <p className="text-sm text-muted">No feedback yet.</p>
                <p className="mx-auto mt-1 max-w-[16rem] text-xs leading-relaxed text-faint">
                  Each sentence you say is analysed in the background. Notes collect here without interrupting the call.
                </p>
              </div>
            ) : (
              cards.map((c) => <Card key={c.turn} c={c} />)
            )}
            {feedbackErrors > 0 && (
              <p className="text-xs text-amber-300/80">{feedbackErrors} turn{feedbackErrors > 1 ? "s" : ""} couldn&apos;t be analysed.</p>
            )}
          </div>
        </aside>
      )}
    </>
  );
}
