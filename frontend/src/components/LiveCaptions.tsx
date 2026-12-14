"use client";

import type { CaptionLine } from "@/types/bolenglish";

interface Props {
  lines: CaptionLine[];
  visible: boolean;
}

const SHOWN = 3;

/**
 * Last few lines of the conversation. The box always keeps its height, and hiding only
 * fades it, so toggling captions never moves the orb or the dock.
 */
export function LiveCaptions({ lines, visible }: Props) {
  const recent = lines.slice(-SHOWN);
  return (
    <div
      aria-live="polite"
      aria-hidden={!visible}
      className={`h-[7.5rem] w-full max-w-xl overflow-hidden transition-opacity duration-200 ${
        visible ? "opacity-100" : "pointer-events-none opacity-0"
      }`}
    >
      {recent.length === 0 ? (
        <p className="pt-10 text-center text-sm text-faint">Captions appear here as you talk.</p>
      ) : (
        <ul className="flex h-full flex-col justify-end gap-1.5">
          {recent.map((l, i) => (
            <li
              key={l.id}
              className={`flex gap-3 text-[15px] leading-snug transition-opacity ${
                i < recent.length - 1 ? "opacity-50" : "opacity-100"
              }`}
            >
              <span className="w-12 shrink-0 pt-0.5 text-right font-mono text-[10px] uppercase tracking-widest text-faint">
                {l.who === "learner" ? "You" : "Tutor"}
              </span>
              <span className={`line-clamp-2 ${l.partial ? "text-muted" : l.who === "learner" ? "text-ink" : "text-zinc-300"}`}>
                {l.text}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
