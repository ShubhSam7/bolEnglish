import type { Mistake } from "@/types/bolenglish";

/** One correction: the learner's words struck through, the fix, and the Hinglish tip. */
export function MistakeRow({ m, count }: { m: Mistake; count?: number }) {
  return (
    <div className="space-y-1">
      <p className="text-[15px] leading-snug">
        <span className="text-rose-300/80 line-through decoration-rose-400/50">{m.original}</span>
        <span className="mx-1.5 text-faint">→</span>
        <span className="text-emerald-300">{m.corrected}</span>
        {count && count > 1 && (
          <span className="ml-2 rounded border border-hairline px-1 align-middle font-mono text-[10px] text-muted">×{count}</span>
        )}
        {m.impact === "high" && (
          <span className="ml-2 rounded border border-amber-400/25 px-1 align-middle font-mono text-[10px] uppercase text-amber-300/90">unclear</span>
        )}
      </p>
      <p className="text-[13px] leading-relaxed text-muted">{m.explanation_hinglish}</p>
    </div>
  );
}
