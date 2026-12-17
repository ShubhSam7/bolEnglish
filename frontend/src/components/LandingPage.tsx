"use client";

import { ArrowRight, Check, Play, Pointer, PointerOff, Volume2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { Wordmark } from "@/components/AppShell";
import { CausticsCanvas } from "@/components/CausticsCanvas";
import { Label, SectionHead } from "@/components/Editorial";
import { ThemeSwitcher, useTheme } from "@/components/ThemeProvider";
import { speak } from "@/lib/api";
import type { ThemeId } from "@/lib/theme";

const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

const cta = "float-pill flex h-12 items-center gap-2 rounded-full bg-cta px-6 text-sm font-medium text-on-cta transition-opacity hover:opacity-90";

// ------------------------------------------------------------------ 01 · the stage demo
type Line = { who: "you" | "tutor"; text: string };
type DemoStep = { at: number; line?: Line; state: string; notes?: number; tip?: boolean };

/** A ten-second call: the learner's slip is noted silently, the tutor just keeps talking, the tip comes after. */
const DEMO: DemoStep[] = [
  { at: 0, state: "Listening…", line: { who: "you", text: "I am living in Bangalore since two years." } },
  { at: 2600, state: "Listening…", notes: 1 },
  { at: 3000, state: "Tutor speaking…", line: { who: "tutor", text: "Two years! What brought you to Bangalore?" } },
  { at: 5600, state: "Listening…", line: { who: "you", text: "For my job. I work in one startup." } },
  { at: 7600, state: "Listening…", notes: 2 },
  { at: 7900, state: "Tutor speaking…", line: { who: "tutor", text: "Nice, startups move fast. What do you build there?" } },
  { at: 10000, state: "Call ended", tip: true },
];

function useDemo() {
  const [step, setStep] = useState(-1);
  const timers = useRef<number[]>([]);
  const run = useCallback(() => {
    timers.current.forEach(clearTimeout);
    setStep(0);
    timers.current = DEMO.slice(1).map((s, i) => window.setTimeout(() => setStep(i + 1), s.at));
  }, []);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const upto = step < 0 ? [] : DEMO.slice(0, step + 1);
  return {
    running: step >= 0 && step < DEMO.length - 1,
    started: step >= 0,
    state: upto.at(-1)?.state ?? "Ready",
    lines: upto.filter((s) => s.line).map((s) => s.line!),
    notes: upto.reduce((n, s) => s.notes ?? n, 0),
    tip: Boolean(upto.at(-1)?.tip),
    run,
  };
}

function Toggle({ options, value, onChange, label }: {
  options: { value: string; label: string; icon?: ReactNode }[]; value: string; onChange: (v: string) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full border border-hairline bg-surface p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
                className={`flex h-8 items-center gap-1.5 rounded-full px-3 text-xs transition-colors ${
                  value === o.value ? "bg-subtle text-ink" : "text-muted hover:text-ink"
                }`}>
          {o.icon}{o.label}
        </button>
      ))}
    </div>
  );
}

function Stage({ pageTheme }: { pageTheme: ThemeId }) {
  const [theme, setTheme] = useState<ThemeId | null>(null);
  const [touch, setTouch] = useState(true);
  const demo = useDemo();
  const stageTheme = theme ?? pageTheme;
  const speaking = demo.state.startsWith("Tutor") || (demo.running && demo.state === "Listening…");
  const level = useCallback(() => {
    if (!speaking) return 0;
    const t = performance.now() / 1000;
    return 0.35 + 0.3 * Math.abs(Math.sin(t * 5.1) * Math.sin(t * 1.9));
  }, [speaking]);

  return (
    <section id="stage" className="scroll-mt-6 space-y-6">
      <SectionHead index="01" large title="Natural flow, zero interruption"
                   aside="Talk the way you would with a friend. Slips are noted silently in the background, the tutor keeps the conversation moving, and the coaching arrives the moment you hang up." />

      <div className="flex flex-wrap items-center gap-2.5">
        <Toggle label="Stage theme" value={stageTheme} onChange={(v) => setTheme(v as ThemeId)}
                options={[{ value: "day", label: "Day" }, { value: "night", label: "Night" }]} />
        <Toggle label="Touch" value={touch ? "on" : "off"} onChange={(v) => setTouch(v === "on")}
                options={[{ value: "on", label: "Touch on", icon: <Pointer size={12} /> },
                          { value: "off", label: "Touch off", icon: <PointerOff size={12} /> }]} />
        <button type="button" onClick={demo.run} disabled={demo.running}
                className="flex h-9 items-center gap-1.5 rounded-full bg-cta px-4 text-xs font-medium text-on-cta hover:opacity-90 disabled:opacity-50">
          <Play size={12} /> {demo.running ? "Demo running…" : demo.started ? "Run it again" : "Run 10s live demo"}
        </button>
        <span className="font-mono text-[11px] text-faint">Move across the water, or tap it.</span>
      </div>

      <div data-theme={stageTheme} className="relative h-[440px] overflow-hidden rounded-[24px] border border-hairline sm:h-[480px]">
        <CausticsCanvas theme={stageTheme} interactive={touch} audioLevel={level} className="absolute inset-0" />
        <div className="pointer-events-none absolute inset-0 flex flex-col p-4 sm:p-6">
          <div className="flex items-center justify-between gap-3">
            <span className="float-pill rounded-full border border-hairline bg-surface/90 px-3.5 py-1.5 font-mono text-[11px] text-muted">
              Free Talk · Tech &amp; Career
            </span>
            <span className={`rounded-full border border-hairline bg-surface/90 px-3 py-1.5 font-mono text-[11px] tabular-nums transition-opacity ${
              demo.notes ? "text-ink opacity-100" : "opacity-0"
            }`}>
              <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle" />
              {demo.notes} note{demo.notes === 1 ? "" : "s"} saved for later
            </span>
          </div>

          <div className="mt-auto flex flex-col items-center gap-3 pb-2">
            <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted">{demo.state}</span>
            <div className="flex w-full max-w-lg flex-col gap-2">
              {demo.lines.slice(-2).map((l, i) => (
                <p key={`${demo.lines.length}-${i}`}
                   className={`animate-card-in float-pill max-w-[85%] rounded-2xl border border-hairline px-4 py-2.5 text-[15px] leading-snug ${
                     l.who === "you" ? "self-end bg-surface text-ink" : "self-start bg-cta text-on-cta"
                   }`}>
                  {l.text}
                </p>
              ))}
              {!demo.started && (
                <p className="self-center rounded-full border border-hairline bg-surface/90 px-4 py-2 text-sm text-muted">
                  Press <span className="text-ink">Run 10s live demo</span> to hear how a call flows.
                </p>
              )}
            </div>
          </div>
        </div>

        {demo.tip && (
          <aside className="animate-drawer-in float-pill absolute inset-x-4 bottom-4 rounded-2xl border border-hairline bg-surface p-5 sm:inset-x-auto sm:right-6 sm:top-6 sm:bottom-auto sm:w-[340px]">
            <Label className="text-accent">After the call · Hinglish tip</Label>
            <p className="mt-3 text-sm text-muted line-through decoration-correction/70">living in Bangalore since two years</p>
            <p className="mt-1 text-[15px] text-ink">I&rsquo;ve been living in Bangalore for two years.</p>
            <p className="mt-3 text-sm leading-relaxed text-muted">
              Time ki length (two years) ke saath &lsquo;for&rsquo; lagao; &lsquo;since&rsquo; sirf starting point ke saath: since 2023.
            </p>
          </aside>
        )}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ 02 · anatomy
const ANATOMY = [
  ["Live Voice Loop", "Sub-1.5 s conversational replies over WebRTC, with TURN for mobile data."],
  ["Verbatim Scribe STT", "Captures your exact phrasing, without quietly fixing your mistakes."],
  ["Natural Flow", "Never repeats your full sentence back; keeps a real dialogue moving."],
  ["Silent Hinglish Log", "Flags grammar and phrasing quietly in the background."],
  ["Targeted Drills", "Only nudges repeated, high-impact habits during the call."],
  ["30-Day Memory", "Tracks recurring patterns across calls into daily micro-lessons."],
];

const SPEC: [string, [string, string][]][] = [
  ["Pipeline", [
    ["live stt", "ElevenLabs Scribe v2 realtime"],
    ["reply llm", "Groq gpt-oss-120b · Gemini backup"],
    ["voice tts", "ElevenLabs Flash v2.5"],
    ["feedback stt", "ElevenLabs Scribe v3"],
    ["median latency", "≈ 1.4 s to first word"],
  ]],
  ["Tokens", [
    ["floor day", "#CDE5E4"],
    ["floor night", "#06201F"],
    ["light night", "#3EA89D"],
    ["cell size", "150 px"],
  ]],
];

function Anatomy() {
  return (
    <section id="anatomy" className="scroll-mt-6 space-y-8">
      <SectionHead index="02" large title="Anatomy and tokens"
                   aside="Two loops run side by side. The fast loop listens and answers in about a second; the slow loop transcribes every sentence word for word and writes your Hinglish coaching, without ever interrupting." />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <ol className="grid gap-px overflow-hidden rounded-2xl border border-hairline bg-hairline sm:grid-cols-2">
          {ANATOMY.map(([title, body], i) => (
            <li key={title} className="bg-surface p-5">
              <span className="flex h-6 w-6 items-center justify-center rounded-md bg-accent-soft font-mono text-xs text-accent">{i + 1}</span>
              <p className="mt-3 font-medium">{title}</p>
              <p className="mt-1 text-sm leading-relaxed text-muted">{body}</p>
            </li>
          ))}
        </ol>
        <div className="space-y-6 font-mono text-[13px]">
          {SPEC.map(([group, rows]) => (
            <dl key={group}>
              <dt className="pb-2 text-[11px] uppercase tracking-[0.14em] text-faint">{group}</dt>
              {rows.map(([k, v]) => (
                <div key={k} className="flex items-baseline justify-between gap-4 border-t border-hairline py-2.5">
                  <span className="text-muted">{k}</span>
                  <span className="flex items-center gap-2 text-right text-ink">
                    {v.startsWith("#") && <span className="h-3 w-3 rounded-sm border border-hairline" style={{ background: v }} />}
                    {v}
                  </span>
                </div>
              ))}
            </dl>
          ))}
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ 03 · scorecard + topics
const FLAGS = {
  since: {
    said: "since two years", natural: "I've been living here for two years.",
    tip: "Time ki length ke saath 'for' lagao. 'Since' sirf starting point ke saath: since 2023, since Monday.",
  },
  revert: {
    said: "revert back to them", natural: "I'll get back to them by this evening.",
    tip: "'Revert' ka matlab hai pehle jaisi state mein wapas jaana. Jawab ke liye 'reply' ya 'get back to' bolo.",
  },
} as const;
type FlagId = keyof typeof FLAGS;

const TOPIC_OPENERS: Record<string, string> = {
  "Tech & Career": "What are you working on at the moment?",
  Startups: "If you started a company tomorrow, what would it do?",
  Travel: "Where did you go on your last trip?",
  "Daily Life": "How did your morning go today?",
  Cricket: "Did you catch the last match?",
  Movies: "Seen anything good this week?",
};

function ScorecardPreview() {
  const [flag, setFlag] = useState<FlagId>("since");
  const [topics, setTopics] = useState<string[]>(["Tech & Career", "Cricket", "Travel"]);
  const f = FLAGS[flag];
  const toggle = (t: string) => setTopics((cur) => cur.includes(t) ? (cur.length > 3 ? cur.filter((x) => x !== t) : cur)
    : cur.length < 5 ? [...cur, t] : cur);
  const phrase = (id: FlagId) => (
    <button type="button" onClick={() => setFlag(id)} aria-pressed={flag === id}
            className={`flagged rounded-sm px-0.5 transition-colors ${flag === id ? "bg-correction-soft" : "hover:bg-hover"}`}>
      {FLAGS[id].said}
    </button>
  );

  return (
    <section id="scorecard" className="scroll-mt-6 space-y-8">
      <SectionHead index="03" large title="A scorecard that speaks Hinglish"
                   aside="After every call: a score, the full transcript with your slips underlined, and a plain Hinglish explanation of each one. Tap an underline." />
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-hairline bg-surface p-6">
          <div className="space-y-5 text-[16px] leading-relaxed">
            <div>
              <Label>You · 1</Label>
              <p className="mt-1.5">I am living in Bangalore {phrase("since")}.</p>
            </div>
            <div>
              <Label>Tutor</Label>
              <p className="mt-1.5 text-muted">Two years! What brought you there?</p>
            </div>
            <div>
              <Label>You · 2</Label>
              <p className="mt-1.5">My manager asked me, so I will {phrase("revert")} by evening.</p>
            </div>
          </div>
          <div key={flag} className="animate-card-in mt-6 rounded-xl border border-hairline bg-canvas p-5">
            <Label className="text-accent">Hinglish coach</Label>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div>
                <Label>Avoid</Label>
                <p className="mt-1 text-muted line-through decoration-correction/70">{f.said}</p>
              </div>
              <div className="border-l-2 border-accent pl-3">
                <Label>Natural</Label>
                <p className="mt-1 text-ink">{f.natural}</p>
              </div>
            </div>
            <p className="mt-4 text-sm leading-relaxed text-muted">{f.tip}</p>
            <button type="button" onClick={() => speak(f.natural, 0.9)}
                    className="mt-4 flex h-9 items-center gap-2 rounded-full border border-hairline-strong px-4 text-sm hover:bg-hover">
              <Volume2 size={15} /> Hear natural
            </button>
          </div>
        </div>

        <div className="flex flex-col gap-6">
          <div className="rounded-2xl border border-hairline bg-surface p-6">
            <Label>Your Free Talk, your topics · pick 3–5</Label>
            <div className="mt-4 flex flex-wrap gap-2">
              {Object.keys(TOPIC_OPENERS).map((t) => {
                const on = topics.includes(t);
                return (
                  <button key={t} type="button" aria-pressed={on} onClick={() => toggle(t)}
                          className={`flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-sm transition-colors ${
                            on ? "border-accent bg-accent-soft text-ink" : "border-hairline text-muted hover:text-ink"
                          }`}>
                    {on && <Check size={13} className="text-accent" />}{t}
                  </button>
                );
              })}
            </div>
            <ul className="mt-5 space-y-2 border-t border-hairline pt-4">
              {topics.map((t) => (
                <li key={t} className="flex gap-3 text-sm">
                  <span className="w-28 shrink-0 font-mono text-[11px] text-faint">{t}</span>
                  <span className="text-ink">&ldquo;{TOPIC_OPENERS[t]}&rdquo;</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="flex flex-1 flex-col justify-between gap-6 rounded-2xl bg-cta p-6 text-on-cta">
            <p className="display text-[28px] leading-[1.1]">Ten minutes a day. <span className="accent-serif">Out loud.</span></p>
            <Link href="/login" className="flex h-11 w-fit items-center gap-2 rounded-full bg-canvas px-5 text-sm font-medium text-ink hover:opacity-90">
              Start practicing <ArrowRight size={15} />
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ page
/**
 * The signed-out home page. Day until the visitor picks a theme (the studio inside defaults to Night); the
 * choice is shared with the app.
 */
export function LandingPage() {
  const { theme: chosenTheme, chosen, setTheme } = useTheme();
  const theme: ThemeId = chosen ? chosenTheme : "day";

  return (
    <div data-theme={theme} className="scroll-quiet h-dvh overflow-y-auto">
      <section className="relative flex min-h-[88vh] flex-col overflow-hidden">
        <CausticsCanvas theme={theme} interactive className="absolute inset-0" />

        <header className="relative z-10 mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-5 sm:px-10">
          <Wordmark />
          <nav aria-label="Sections" className="hidden items-center gap-7 text-sm text-muted md:flex">
            {[["stage", "Stage"], ["anatomy", "Anatomy"], ["scorecard", "Scorecard"]].map(([id, label]) => (
              <button key={id} type="button" onClick={() => scrollTo(id)} className="transition-colors hover:text-ink">{label}</button>
            ))}
          </nav>
          <div className="flex items-center gap-2.5">
            <span className="sm:hidden"><ThemeSwitcher compact value={theme} onChange={setTheme} /></span>
            <span className="hidden sm:block"><ThemeSwitcher value={theme} onChange={setTheme} /></span>
            <Link href="/login" className="hidden h-9 items-center rounded-full bg-cta px-4 text-sm font-medium text-on-cta hover:opacity-90 sm:flex">
              Start Practicing
            </Link>
          </div>
        </header>

        <div className="pointer-events-none relative z-10 mx-auto flex w-full max-w-4xl flex-1 flex-col items-center justify-center px-6 pb-16 text-center">
          <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-muted">For Hindi &amp; Hinglish speakers</p>
          <h1 className="display float-text mt-5 text-[clamp(44px,8vw,96px)] font-bold leading-[0.98]">
            Speak English <span className="accent-serif text-accent">naturally.</span><br />No awkward pauses.
          </h1>
          <p className="mt-6 max-w-xl text-[17px] leading-relaxed text-muted">
            Live voice practice for Hindi speakers. Natural conversation during the call; detailed Hinglish coaching
            the moment you hang up.
          </p>
          <div className="pointer-events-auto mt-9 flex flex-wrap items-center justify-center gap-3">
            <Link href="/login" className={cta}>Start Practicing <ArrowRight size={16} /></Link>
            <button type="button" onClick={() => scrollTo("stage")}
                    className="flex h-12 items-center rounded-full px-5 text-sm text-ink underline decoration-hairline-strong underline-offset-4 hover:decoration-accent">
              See how it works
            </button>
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-6xl space-y-24 px-5 py-20 sm:px-10">
        <Stage pageTheme={theme} />
        <Anatomy />
        <ScorecardPreview />
      </div>

      <footer className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 border-t border-hairline px-5 py-8 sm:px-10">
        <Wordmark />
        <span className="font-mono text-xs text-faint">Speak first. Polish after.</span>
      </footer>
    </div>
  );
}
