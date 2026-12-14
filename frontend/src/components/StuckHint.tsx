"use client";

import { X } from "lucide-react";
import { useEffect, useState } from "react";

import { useStoredFlag } from "@/hooks/useBrowserState";
import type { CallState } from "@/types/bolenglish";

interface Props {
  state: CallState;
  learnerSpeaking: boolean;
}

const QUIET_MS = 7000;
const DISMISSED_KEY = "bol.stuckHintDismissed";
const MORE_EXAMPLES = [
  "How do I say 'chutti' in English?",
  "Ek minute, let me think.",
];

/**
 * A safety net for beginners who freeze: after 7 s of silence on their turn, a small pill reminds them they
 * can just ask the tutor for the English (the tutor prompt already answers "isko English mein kya bolte
 * hain?"). Hidden while anyone speaks; can be dismissed for good. Its slot keeps a fixed height, so it never
 * moves the orb or the captions.
 */
export function StuckHint({ state, learnerSpeaking }: Props) {
  const [dismissed, setDismissed] = useStoredFlag(DISMISSED_KEY, false);
  const [expanded, setExpanded] = useState(false);
  const quiet = state === "listening" && !learnerSpeaking;

  // Each quiet stretch gets a number; the timer marks that stretch as "long enough". Derived during render
  // (React's adjust-state-on-change pattern) so no effect sets state synchronously.
  const [stretch, setStretch] = useState({ quiet, n: 0 });
  if (stretch.quiet !== quiet) setStretch({ quiet, n: quiet ? stretch.n + 1 : stretch.n });
  const [dueFor, setDueFor] = useState<number | null>(null);

  useEffect(() => {
    if (!quiet) return;
    const n = stretch.n;
    const id = setTimeout(() => setDueFor(n), QUIET_MS);
    return () => clearTimeout(id);
  }, [quiet, stretch.n]);

  const visible = quiet && dueFor === stretch.n && !dismissed;

  return (
    <div className="relative flex h-10 w-full justify-center" aria-live="polite">
      <div
        aria-hidden={!visible}
        className={`flex items-center gap-1 transition-opacity duration-300 ${
          visible ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
      >
        <button
          type="button"
          onClick={() => setExpanded(!expanded)}
          aria-expanded={expanded}
          tabIndex={visible ? 0 : -1}
          className="rounded-full border border-hairline bg-surface px-4 py-1.5 text-sm text-muted hover:text-ink"
        >
          Stuck? Just ask: <span className="text-ink">&lsquo;Isko English mein kya bolte hain?&rsquo;</span>
        </button>
        <button
          type="button"
          onClick={() => setDismissed(true)}
          aria-label="Don't show this hint again"
          tabIndex={visible ? 0 : -1}
          className="rounded-full p-1.5 text-faint hover:text-ink"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      {visible && expanded && (
        <ul className="absolute top-11 z-10 rounded-xl border border-hairline bg-surface px-4 py-2.5 text-sm text-muted">
          {MORE_EXAMPLES.map((e) => (
            <li key={e} className="py-0.5">&ldquo;{e}&rdquo;</li>
          ))}
        </ul>
      )}
    </div>
  );
}
