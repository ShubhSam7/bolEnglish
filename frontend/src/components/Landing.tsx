"use client";

import { ArrowRight, AudioLines, NotebookPen, Sparkles } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { AcousticOrb } from "@/components/AcousticOrb";
import { Wordmark } from "@/components/AppShell";
import { ThemeSwitcher } from "@/components/ThemeProvider";
import type { CallState } from "@/types/bolenglish";

/** A short scripted loop for the preview orb: the learner talks, the tutor thinks, then answers. */
const SCRIPT: { state: CallState; learner: boolean; ms: number; line: string }[] = [
  { state: "listening", learner: true, ms: 3200, line: "Yesterday I go to office and meeting was very long." },
  { state: "thinking", learner: false, ms: 900, line: "Yesterday I go to office and meeting was very long." },
  { state: "speaking", learner: false, ms: 3400, line: "Long meetings are tiring! What was it about?" },
];

function PreviewOrb() {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const id = setTimeout(() => setStep((s) => (s + 1) % SCRIPT.length), SCRIPT[step].ms);
    return () => clearTimeout(id);
  }, [step]);
  const cur = SCRIPT[step];
  // Synthetic levels: a gently varying "voice" for whoever is talking.
  const getLevels = useCallback(() => {
    const t = performance.now() / 1000;
    const v = 0.25 + 0.2 * Math.abs(Math.sin(t * 5.3) * Math.sin(t * 1.7));
    return { mic: cur.learner ? v : 0.02, tutor: cur.state === "speaking" ? v : 0 };
  }, [cur]);

  return (
    <div className="relative flex flex-col items-center rounded-2xl border border-hairline bg-surface px-6 pb-7 pt-4">
      <div className="flex w-full items-center justify-between font-mono text-[11px] text-faint">
        <span>Free talk · Cricket</span>
        <span className="tabular-nums">02:14</span>
      </div>
      <AcousticOrb state={cur.state} getLevels={getLevels} learnerSpeaking={cur.learner} learnerPaused={false}
                   muted={false} size={240} />
      <p className="h-12 max-w-xs text-center text-[15px] leading-snug text-ink">
        <span className="mr-2 font-mono text-[10px] uppercase tracking-[0.14em] text-faint">
          {cur.learner || cur.state === "thinking" ? "You" : "Tutor"}
        </span>
        {cur.line}
      </p>
      <span className="absolute -right-3 top-16 rounded-full border border-hairline bg-canvas px-3 py-1 font-mono text-[11px] text-muted shadow-[var(--shadow)]">
        <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle" />3 notes logged
      </span>
    </div>
  );
}

const STEPS = [
  {
    icon: AudioLines, title: "Speak naturally",
    body: "A real voice call. Talk about cricket, your job or your weekend; Hinglish is fine when you're stuck.",
  },
  {
    icon: Sparkles, title: "Zero-interruption flow",
    body: "The tutor keeps the conversation going. Mistakes are logged silently instead of breaking your flow.",
  },
  {
    icon: NotebookPen, title: "Hinglish scorecard + 30-day memory",
    body: "After the call: a score, every flagged phrase with a Hinglish explanation, and a tutor that remembers.",
  },
];

/** The signed-out home page: what BolEnglish is, how a session works, and the way in. */
export function Landing() {
  return (
    <div className="scroll-quiet h-screen overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 sm:px-10">
        <header className="flex items-center justify-between py-7">
          <Wordmark />
          <Link href="/login" className="text-sm text-muted transition-colors hover:text-ink">Sign in</Link>
        </header>

        <section className="grid items-center gap-12 py-10 md:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] md:py-16">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-accent">For Hindi &amp; Hinglish speakers</p>
            <h1 className="mt-5 font-serif text-[clamp(44px,6.4vw,76px)] leading-[0.98] tracking-tight">
              Speak English the way you <span className="italic">think</span>, out loud.
            </h1>
            <p className="mt-6 max-w-lg text-[17px] leading-relaxed text-muted">
              A spoken-English studio built around one honest conversation at a time. Talk freely; get a calm,
              detailed scorecard afterwards.
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-4">
              <Link href="/login" className="flex h-12 items-center gap-2 rounded-lg bg-accent px-6 text-sm font-medium text-on-accent transition-opacity hover:opacity-90">
                Start practicing <ArrowRight size={16} />
              </Link>
              <span className="font-mono text-xs text-faint">Replies in about a second · works on mobile data</span>
            </div>
          </div>
          <PreviewOrb />
        </section>

        <section aria-labelledby="how" className="border-t border-hairline py-14">
          <h2 id="how" className="font-serif text-4xl">How a session works</h2>
          <ol className="mt-10 grid gap-10 md:grid-cols-3 md:gap-8">
            {STEPS.map(({ icon: Icon, title, body }, i) => (
              <li key={title} className="border-t border-hairline pt-5">
                <div className="flex items-center gap-3">
                  <span className="font-mono text-xs text-faint">Step {i + 1}</span>
                  <Icon size={16} strokeWidth={1.75} className="text-accent" />
                </div>
                <h3 className="mt-3 text-lg font-medium">{title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-muted">{body}</p>
              </li>
            ))}
          </ol>
        </section>

        <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-hairline py-8">
          <ThemeSwitcher />
          <Link href="/login" className="flex items-center gap-1.5 text-sm text-muted hover:text-ink">
            Create a free account <ArrowRight size={14} />
          </Link>
        </footer>
      </div>
    </div>
  );
}
