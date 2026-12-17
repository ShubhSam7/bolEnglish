"use client";

import { ArrowLeft, ArrowRight, Check, Flame, Loader2, NotebookPen, Plus, Waves } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { Wordmark } from "@/components/AppShell";
import { getProfile, needsSignIn, saveProfile } from "@/lib/api";
import { useSession } from "@/lib/auth-client";
import { writeCache } from "@/lib/cache";
import { GOALS, LEVELS, TOPICS } from "@/lib/practice";
import type { Level } from "@/types/bolenglish";

const MIN_TOPICS = 3;
const MAX_TOPICS = 5;

const FEATURES = [
  { icon: Waves, title: "Natural Flow", body: "The tutor keeps the conversation moving and only steps in when your meaning gets lost." },
  { icon: NotebookPen, title: "Silent Coaching", body: "Every mistake is logged quietly, then explained in Hinglish on your scorecard." },
  { icon: Flame, title: "Daily Streak", body: "A small daily goal and a streak, so ten minutes a day turns into a habit." },
];

/** Two steps after sign-up: what the studio does, then topics (3-5), level and a daily goal. */
export default function OnboardingPage() {
  const router = useRouter();
  const userId = useSession().data?.user.id;
  const [step, setStep] = useState<1 | 2>(1);
  const [topics, setTopics] = useState<string[]>([]);
  const [custom, setCustom] = useState("");
  const [level, setLevel] = useState<Level>("intermediate");
  const [goal, setGoal] = useState(10);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Editing later: start from the saved choices.
  useEffect(() => {
    getProfile().then((p) => {
      if (!p.onboarded_at) return;
      setTopics(p.topics);
      setLevel(p.level);
      setGoal(p.daily_goal_mins);
      setStep(2);
    }).catch((e) => { if (needsSignIn(e)) router.replace("/login?next=/onboarding"); });
  }, [router]);

  const choices = [...TOPICS, ...topics.filter((t) => !(TOPICS as readonly string[]).includes(t))];
  const toggle = (t: string) => setTopics((cur) => cur.includes(t) ? cur.filter((x) => x !== t)
    : cur.length >= MAX_TOPICS ? cur : [...cur, t]);

  const addCustom = (e: FormEvent) => {
    e.preventDefault();
    const t = custom.trim().replace(/\s+/g, " ").slice(0, 40);
    if (!t) return;
    if (!topics.some((x) => x.toLowerCase() === t.toLowerCase()) && topics.length < MAX_TOPICS) setTopics([...topics, t]);
    setCustom("");
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const saved = await saveProfile({ topics, level, daily_goal_mins: goal });
      if (userId) writeCache(userId, "profile", saved, true);   // the hub opens with the new choices
      router.replace("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  const ready = topics.length >= MIN_TOPICS && topics.length <= MAX_TOPICS;

  return (
    <div className="scroll-quiet h-dvh overflow-y-auto">
      <div className="mx-auto flex min-h-full max-w-3xl flex-col px-6 py-8 sm:px-10">
        <div className="flex items-center justify-between">
          <Wordmark />
          <span className="section-index">0{step} / 02</span>
        </div>

        {step === 1 ? (
          <section className="my-auto py-12">
            <p className="section-index">01 · How it works</p>
            <h1 className="display mt-4 text-[clamp(40px,6vw,60px)] leading-[1.02] tracking-tight">
              A quieter way to <span className="accent-serif text-accent">practise</span>.
            </h1>
            <p className="mt-4 max-w-xl text-[17px] leading-relaxed text-muted">
              Three ideas shape every session. Then pick what you like talking about.
            </p>
            <ul className="mt-10 grid gap-8 sm:grid-cols-3 sm:gap-6">
              {FEATURES.map(({ icon: Icon, title, body }) => (
                <li key={title} className="border-t border-hairline pt-4">
                  <Icon size={18} strokeWidth={1.75} className="text-accent" />
                  <h2 className="mt-3 font-medium">{title}</h2>
                  <p className="mt-1.5 text-sm leading-relaxed text-muted">{body}</p>
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => setStep(2)}
                    className="mt-12 flex h-12 items-center gap-2 rounded-full bg-cta px-6 text-sm font-medium text-on-cta hover:opacity-90">
              Choose my topics <ArrowRight size={16} />
            </button>
          </section>
        ) : (
          <section className="py-12">
            <p className="section-index">02 · Your practice</p>
            <h1 className="display mt-4 text-[clamp(36px,5vw,52px)] leading-[1.05] tracking-tight">What do you like talking about?</h1>
            <p className="mt-3 text-muted">
              Pick {MIN_TOPICS} to {MAX_TOPICS}. Your tutor brings these up and your sprints draw from them.
              <span className="ml-2 font-mono text-sm tabular-nums text-ink">{topics.length}/{MAX_TOPICS}</span>
            </p>

            <div className="mt-8 flex flex-wrap gap-2.5" role="group" aria-label="Topics">
              {choices.map((t) => {
                const on = topics.includes(t);
                const full = !on && topics.length >= MAX_TOPICS;
                return (
                  <button key={t} type="button" aria-pressed={on} onClick={() => toggle(t)} disabled={full}
                          className={`flex h-10 items-center gap-2 rounded-full border px-4 text-sm transition-colors disabled:opacity-40 ${
                            on ? "border-accent bg-accent-soft text-ink" : "border-hairline text-muted hover:border-hairline-strong hover:text-ink"
                          }`}>
                    {on && <Check size={14} className="text-accent" />}{t}
                  </button>
                );
              })}
            </div>
            <form onSubmit={addCustom} className="mt-4 flex max-w-sm gap-2">
              <input value={custom} onChange={(e) => setCustom(e.target.value)} maxLength={40}
                     placeholder="Add your own topic" aria-label="Add your own topic"
                     className="h-10 flex-1 rounded-full border border-hairline bg-surface px-4 text-sm outline-none placeholder:text-faint focus:border-accent" />
              <button type="submit" disabled={!custom.trim() || topics.length >= MAX_TOPICS} aria-label="Add topic"
                      className="flex h-10 w-10 items-center justify-center rounded-full border border-hairline text-muted hover:text-ink disabled:opacity-40">
                <Plus size={16} />
              </button>
            </form>

            <h2 className="mt-12 text-sm font-medium">Your level</h2>
            <div className="mt-3 grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Level">
              {LEVELS.map((l) => (
                <button key={l.value} type="button" role="radio" aria-checked={level === l.value} onClick={() => setLevel(l.value)}
                        className={`rounded-xl border px-4 py-3 text-left transition-colors ${
                          level === l.value ? "border-accent bg-accent-soft" : "border-hairline hover:border-hairline-strong"
                        }`}>
                  <p className="text-sm font-medium">{l.label}</p>
                  <p className="mt-0.5 text-xs text-muted">{l.hint}</p>
                </button>
              ))}
            </div>

            <h2 className="mt-10 text-sm font-medium">Daily speaking goal</h2>
            <div className="mt-3 flex flex-wrap gap-2" role="radiogroup" aria-label="Daily goal">
              {GOALS.map((g) => (
                <button key={g} type="button" role="radio" aria-checked={goal === g} onClick={() => setGoal(g)}
                        className={`h-10 rounded-full border px-4 font-mono text-sm tabular-nums transition-colors ${
                          goal === g ? "border-accent bg-accent-soft text-ink" : "border-hairline text-muted hover:text-ink"
                        }`}>
                  {g} min
                </button>
              ))}
            </div>

            {error && <p className="mt-8 text-sm text-correction" role="alert">{error}</p>}
            <div className="mt-12 flex items-center gap-4">
              <button type="button" onClick={() => setStep(1)}
                      className="flex h-12 items-center gap-2 rounded-lg px-3 text-sm text-muted hover:text-ink">
                <ArrowLeft size={16} /> Back
              </button>
              <button type="button" onClick={save} disabled={!ready || busy}
                      className="flex h-12 items-center gap-2 rounded-full bg-cta px-6 text-sm font-medium text-on-cta hover:opacity-90 disabled:opacity-40">
                {busy ? <Loader2 size={16} className="animate-spin" /> : null}
                Start practising <ArrowRight size={16} />
              </button>
              {!ready && <span className="text-xs text-faint">Pick at least {MIN_TOPICS} topics</span>}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
