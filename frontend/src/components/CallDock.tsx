"use client";

import { Captions, CaptionsOff, Headphones, Loader2, Mic, MicOff, Phone, PhoneOff } from "lucide-react";
import type { MouseEvent, ReactNode } from "react";

import type { CallState } from "@/types/bolenglish";

interface Props {
  state: CallState;
  muted: boolean;
  captionsOn: boolean;
  onStart: () => void;
  onEnd: () => void;
  onToggleMute: () => void;
  onToggleCaptions: () => void;
}

/** Clicked buttons drop focus, so the Space shortcut can never "click" a focused button. */
const blurThen = (fn: () => void) => (e: MouseEvent<HTMLButtonElement>) => {
  e.currentTarget.blur();
  fn();
};

function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="rounded border border-hairline px-1 font-mono text-[10px] leading-4 text-faint">{children}</kbd>
  );
}

function DockButton({ label, hint, onClick, disabled, active, children }: {
  label: string; hint?: string; onClick: () => void; disabled?: boolean; active?: boolean; children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active}
      title={hint ? `${label} (${hint})` : label}
      disabled={disabled}
      onClick={blurThen(onClick)}
      className={`group flex h-11 items-center gap-2 rounded-full px-3.5 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-35 ${
        active ? "bg-press text-ink" : "text-muted hover:bg-hover hover:text-ink"
      }`}
    >
      {children}
      {hint && <span className="hidden sm:inline"><Kbd>{hint}</Kbd></span>}
    </button>
  );
}

/** Floating control pill, bottom centre of the stage. */
export function CallDock({ state, muted, captionsOn, onStart, onEnd, onToggleMute, onToggleCaptions,
                          className = "pointer-events-none absolute inset-x-0 bottom-6" }: Props & { className?: string }) {
  const inCall = state !== "idle";
  const busy = state === "connecting" || state === "ending";

  return (
    <div className={`flex flex-col items-center gap-2.5 px-4 ${className}`}>
      <div className="pointer-events-auto flex items-center gap-1 rounded-full border border-hairline bg-surface p-1.5 shadow-[var(--shadow)]">
        <DockButton label={muted ? "Unmute" : "Mute"} hint="Space" onClick={onToggleMute}
                    disabled={!inCall || busy} active={muted}>
          {muted ? <MicOff size={18} strokeWidth={1.75} /> : <Mic size={18} strokeWidth={1.75} />}
        </DockButton>

        <button
          type="button"
          onClick={blurThen(inCall ? onEnd : onStart)}
          disabled={state === "ending"}
          aria-label={inCall ? "End call" : "Start call"}
          className={`mx-1 flex h-12 items-center gap-2 rounded-full px-6 text-sm font-medium transition-opacity hover:opacity-90 disabled:opacity-60 ${
            inCall ? "bg-correction text-white" : "bg-accent text-on-accent"
          }`}
        >
          {busy ? <Loader2 size={18} className="animate-spin" />
            : inCall ? <PhoneOff size={18} strokeWidth={1.75} /> : <Phone size={18} strokeWidth={1.75} />}
          <span>{state === "connecting" ? "Connecting" : state === "ending" ? "Wrapping up" : inCall ? "End" : "Start call"}</span>
        </button>

        <DockButton label={captionsOn ? "Hide captions" : "Show captions"} hint="C" onClick={onToggleCaptions}
                    active={captionsOn}>
          {captionsOn ? <Captions size={18} strokeWidth={1.75} /> : <CaptionsOff size={18} strokeWidth={1.75} />}
        </DockButton>
      </div>
      <p className="pointer-events-auto flex items-center gap-1.5 text-xs text-faint">
        <Headphones size={13} strokeWidth={1.75} /> Headphones give the cleanest call
      </p>
    </div>
  );
}
