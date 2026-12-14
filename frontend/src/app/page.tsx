"use client";

import { useEffect, useMemo, useState } from "react";

import { AcousticOrb } from "@/components/AcousticOrb";
import { CallDock } from "@/components/CallDock";
import { FeedbackSidebar, type Telemetry } from "@/components/FeedbackSidebar";
import { LiveCaptions } from "@/components/LiveCaptions";
import { SessionControls } from "@/components/SessionControls";
import { StuckHint } from "@/components/StuckHint";
import { useMediaQuery } from "@/hooks/useBrowserState";
import { useCallSession } from "@/hooks/useCallSession";
import { getScenarios } from "@/lib/api";
import type { CallSession } from "@/hooks/useCallSession";
import type { Level } from "@/types/bolenglish";

function statusText(call: CallSession): string {
  const suffix = call.muted ? " · muted" : "";
  switch (call.state) {
    case "idle": return "Ready when you are";
    case "connecting": return "Connecting to your tutor";
    case "thinking": return "Tutor is thinking";
    case "speaking": return "Tutor speaking" + suffix;
    case "ending": return "Wrapping up your feedback";
    case "listening":
      if (call.learnerSpeaking) return (call.learnerPaused ? "Take your time" : "Listening") + suffix;
      return "Your turn" + suffix;
  }
}

function CallTimer({ startedAt }: { startedAt: number | null }) {
  // Elapsed time is only read inside the interval (never during render), keyed to this call's
  // start, so a new call never flashes the previous call's time.
  const [tick, setTick] = useState<{ startedAt: number; secs: number } | null>(null);
  useEffect(() => {
    if (!startedAt) return;
    const update = () => setTick({ startedAt, secs: Math.max(0, Math.floor((Date.now() - startedAt) / 1000)) });
    const first = setTimeout(update, 0);
    const id = setInterval(update, 500);
    return () => { clearTimeout(first); clearInterval(id); };
  }, [startedAt]);
  const secs = startedAt && tick?.startedAt === startedAt ? tick.secs : 0;
  const mm = String(Math.floor(secs / 60)).padStart(2, "0");
  const ss = String(secs % 60).padStart(2, "0");
  return <span className="font-mono text-sm tabular-nums text-faint">{mm}:{ss}</span>;
}

export default function CallPage() {
  const call = useCallSession();
  const [scenarios, setScenarios] = useState<string[]>([]);
  const [scenario, setScenario] = useState("free_talk");
  const [level, setLevel] = useState<Level>("intermediate");
  const [apiError, setApiError] = useState<string | null>(null);

  useEffect(() => {
    getScenarios()
      .then((s) => setScenarios(Object.keys(s)))
      .catch(() => setApiError("Can't reach the backend. Is uvicorn running on :8000?"));
  }, []);

  // Sidebar: big screens start open (the empty state explains it), phones collapsed. It collapses
  // when a call starts and opens with the summary when it ends; the user can toggle any time.
  const isLarge = useMediaQuery("(min-width: 1024px)");
  const [openOverride, setOpenOverride] = useState<boolean | null>(null);
  const sidebarOpen = openOverride ?? isLarge;
  const [seen, setSeen] = useState({ state: call.state, summary: call.summary });
  if (seen.state !== call.state || seen.summary !== call.summary) {
    // Derived during render (React's "adjust state on prop change" pattern), not in an effect.
    if (call.state === "connecting" && seen.state !== "connecting") setOpenOverride(false);
    if (call.summary && call.summary !== seen.summary) setOpenOverride(true);
    setSeen({ state: call.state, summary: call.summary });
  }

  const telemetry = useMemo<Telemetry>(() => {
    const fl = call.cards.map((c) => c.fluency).filter((f) => f !== null);
    const wpm = call.summary?.fluency?.avg_words_per_minute
      ?? (fl.length ? Math.round(fl.reduce((a, f) => a + f.words_per_minute, 0) / fl.length) : null);
    return {
      wpm,
      fillers: fl.reduce((a, f) => a + f.fillers, 0),
      corrections: call.cards.reduce((a, c) => a + c.mistakes.length, 0),
    };
  }, [call.cards, call.summary]);

  const error = call.error ?? apiError;

  return (
    <div className="flex h-screen overflow-hidden">
      <main className="relative flex min-w-0 flex-1 flex-col items-center justify-center">
        <SessionControls scenarios={scenarios} scenario={scenario} level={level} disabled={call.inCall}
                         onScenario={setScenario} onLevel={setLevel} />

        <div className="flex w-full flex-col items-center px-6 pb-36">
          <AcousticOrb state={call.state} getLevels={call.getLevels} learnerSpeaking={call.learnerSpeaking}
                       learnerPaused={call.learnerPaused} muted={call.muted} />
          <div className="mt-2 flex flex-col items-center gap-1.5">
            <p className="text-[15px] text-ink" aria-live="polite">{statusText(call)}</p>
            <CallTimer startedAt={call.startedAt} />
            <p className={`h-5 text-sm text-rose-300/90 ${error ? "" : "invisible"}`} role="alert">{error}</p>
          </div>
          <div className="mt-2 w-full">
            <StuckHint state={call.state} learnerSpeaking={call.learnerSpeaking} />
          </div>
          <div className="mt-2 w-full flex justify-center">
            <LiveCaptions lines={call.captions} visible={call.captionsOn} />
          </div>
        </div>

        <CallDock state={call.state} muted={call.muted} captionsOn={call.captionsOn}
                  onStart={() => call.start({ scenario, level })} onEnd={call.end}
                  onToggleMute={call.toggleMute} onToggleCaptions={call.toggleCaptions} />
      </main>

      <FeedbackSidebar open={sidebarOpen} onToggle={() => setOpenOverride(!sidebarOpen)} inCall={call.inCall}
                       cards={call.cards} summary={call.summary} telemetry={telemetry}
                       feedbackErrors={call.feedbackErrors} />
    </div>
  );
}
