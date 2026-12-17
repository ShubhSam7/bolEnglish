"use client";

import { NotebookPen, X } from "lucide-react";

import { MistakeRow } from "@/components/MistakeRow";
import type { CallSummary, FeedbackCard } from "@/types/bolenglish";

/** Notes the slow loop has logged so far: one per mistake across all feedback cards. */
export const notesLogged = (cards: FeedbackCard[]) => cards.reduce((n, c) => n + c.mistakes.length, 0);

function NoteCard({ c }: { c: FeedbackCard }) {
  return (
    <article className="animate-card-in space-y-3 border-b border-hairline py-5 last:border-0">
      <div className="flex items-baseline justify-between gap-3">
        <p className="line-clamp-2 text-sm text-muted">&ldquo;{c.verbatim || c.transcript}&rdquo;</p>
        <span className="shrink-0 font-mono text-[10px] text-faint">#{c.turn}</span>
      </div>
      {c.mistakes.length === 0 ? (
        <p className="text-sm text-accent">Clean sentence.</p>
      ) : (
        <>
          {c.mistakes.map((m, i) => <MistakeRow key={i} m={m} />)}
          <p className="text-sm text-ink">
            <span className="mr-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-faint">Natural</span>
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

/** Shown only when the call wasn't saved (no account/database), so there is no scorecard page to open. */
function SummaryBlock({ s }: { s: CallSummary }) {
  return (
    <section className="space-y-4 border-b border-hairline pb-6">
      <h3 className="font-serif text-2xl">Call summary</h3>
      <p className="text-sm text-muted">
        {s.turns === 0 ? "No sentences were analysed. Talk a little longer next time."
          : `${s.turns} sentence${s.turns === 1 ? "" : "s"} analysed.`}
      </p>
      {s.top_mistakes.map((m, i) => <MistakeRow key={`${m.original}-${i}`} m={m} count={m.count} />)}
      {s.other_mistakes > 0 && <p className="text-xs text-faint">+ {s.other_mistakes} smaller ones</p>}
    </section>
  );
}

/**
 * Natural Flow's silent log: a slide-over with the notes collected in the background. Closed by default, so
 * corrections never pull attention from the conversation.
 */
export function CallNotes({ open, onClose, cards, summary, feedbackErrors }: {
  open: boolean; onClose: () => void; cards: FeedbackCard[]; summary: CallSummary | null; feedbackErrors: number;
}) {
  if (!open) return null;
  const n = notesLogged(cards);
  return (
    <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="Notes logged">
      <button type="button" aria-label="Close notes" onClick={onClose} className="absolute inset-0 bg-black/30" />
      <aside className="animate-drawer-in absolute inset-y-0 right-0 flex w-full max-w-[400px] flex-col border-l border-hairline bg-surface">
        <header className="flex items-center justify-between border-b border-hairline px-6 py-5">
          <div>
            <p className="flex items-center gap-2 font-serif text-2xl"><NotebookPen size={18} className="text-accent" /> Silent log</p>
            <p className="mt-1 font-mono text-xs text-faint">{n} note{n === 1 ? "" : "s"} · {cards.length} sentence{cards.length === 1 ? "" : "s"} analysed</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close notes" className="rounded-md p-2 text-faint hover:text-ink">
            <X size={18} />
          </button>
        </header>
        <div className="scroll-quiet flex-1 overflow-y-auto px-6">
          {summary && <div className="pt-5"><SummaryBlock s={summary} /></div>}
          {cards.length === 0 && !summary ? (
            <p className="mx-auto max-w-[17rem] pt-16 text-center text-sm leading-relaxed text-muted">
              Each sentence is analysed in the background. Notes collect here without interrupting the call;
              the full scorecard opens when you end it.
            </p>
          ) : cards.map((c) => <NoteCard key={c.turn} c={c} />)}
          {feedbackErrors > 0 && (
            <p className="py-4 text-xs text-correction">{feedbackErrors} sentence{feedbackErrors > 1 ? "s" : ""} couldn&apos;t be analysed.</p>
          )}
        </div>
      </aside>
    </div>
  );
}
