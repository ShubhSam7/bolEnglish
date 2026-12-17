/**
 * Practice content for the hub: onboarding topics, 60-second sprint prompts, roleplay missions and
 * micro-lessons. Missions mirror backend/app/tutor.py MISSIONS (same keys and objectives).
 */
import type { CallMode, Level, MistakePattern, ProgressResponse } from "@/types/bolenglish";

export const TOPICS = [
  "Tech & Career", "Travel", "Movies & Culture", "Daily Life", "Startups", "Fitness", "Cricket", "Food",
] as const;

export const LEVELS: { value: Level; label: string; hint: string }[] = [
  { value: "beginner", label: "Beginner", hint: "Short sentences, everyday words" },
  { value: "intermediate", label: "Intermediate", hint: "Normal everyday English" },
  { value: "advanced", label: "Advanced", hint: "Natural, idiomatic English" },
];

export const GOALS = [5, 10, 15, 20] as const;

// ---------------------------------------------------------------- sprint prompts
const SPRINT_PROMPTS: Record<string, string[]> = {
  "Tech & Career": [
    "Describe a project you worked on and what you learned from it.",
    "What would your dream job look like five years from now?",
    "Explain your work to someone who has never used a computer.",
  ],
  Travel: [
    "Describe the best trip you have taken and why it was special.",
    "Plan a weekend trip from your city on a small budget.",
    "Which place in India should every visitor see, and why?",
  ],
  "Movies & Culture": [
    "Review a film or series you watched recently.",
    "Which festival do you enjoy most, and how do you celebrate it?",
    "Should old songs be remixed? Give your opinion.",
  ],
  "Daily Life": [
    "Walk me through your morning routine.",
    "Describe your neighbourhood to someone moving there.",
    "What is one small habit that made your life better?",
  ],
  Startups: [
    "Pitch an app idea that solves a problem in your city.",
    "Would you rather work at a startup or a big company? Why?",
    "What makes a founder trustworthy?",
  ],
  Fitness: [
    "Describe your ideal workout week.",
    "Gym or outdoor sports: which is better, and why?",
    "How do you stay healthy when work gets busy?",
  ],
  Cricket: [
    "Describe the most exciting match you remember.",
    "Who is the greatest Indian cricketer, and why?",
    "Should T20 replace Test cricket? Give your view.",
  ],
  Food: [
    "Explain how to cook your favourite dish.",
    "Street food or home food: which do you prefer?",
    "Describe a meal you will never forget.",
  ],
};

const GENERIC_PROMPTS = [
  (t: string) => `Talk about why ${t} matters to you.`,
  (t: string) => `Explain ${t} to a friend who knows nothing about it.`,
  (t: string) => `Describe your best memory connected to ${t}.`,
];

export interface SprintPrompt {
  topic: string;
  prompt: string;
}

/** Every sprint prompt for the learner's topics (custom topics get generic ones). */
export function sprintPrompts(topics: string[]): SprintPrompt[] {
  const list = (topics.length ? topics : ["Daily Life"]).flatMap((topic) =>
    (SPRINT_PROMPTS[topic] ?? GENERIC_PROMPTS.map((f) => f(topic))).map((prompt) => ({ topic, prompt })));
  return list;
}

// ---------------------------------------------------------------- missions
export interface Mission {
  scenario: string;
  title: string;
  role: string;
  objectives: string[];
}

export const MISSIONS: Mission[] = [
  {
    scenario: "tech_standup", title: "Tech stand-up update", role: "Your team lead runs the daily stand-up.",
    objectives: ["Say what you finished yesterday", "Say what you will work on today",
                 "Mention one blocker and ask for help"],
  },
  {
    scenario: "salary_negotiation", title: "Salary & role negotiation", role: "An HR manager walks you through an offer.",
    objectives: ["Ask about the role's responsibilities", "State your expected salary with one reason",
                 "Politely ask for a better offer or a joining bonus"],
  },
  {
    scenario: "cafe_order", title: "Ordering at a cafe", role: "A barista at a busy cafe in Mumbai.",
    objectives: ["Order a drink and a snack", "Ask for one change (less sugar, no ice…)", "Ask for the bill and pay"],
  },
];

// ---------------------------------------------------------------- micro-lessons
export type LessonKind = "Grammar" | "Fluency" | "Phrasing";

export interface Lesson {
  id: string;
  kind: LessonKind;
  title: string;
  avoid: string;
  natural: string;
  explanation: string;
  /** "yours" = built from the learner's own recurring mistake; "starter" = a common one for Hindi speakers. */
  source: "yours" | "starter";
}

const STARTER: Record<LessonKind, Lesson> = {
  Grammar: {
    id: "starter-since-for", kind: "Grammar", title: "For + a length of time", source: "starter",
    avoid: "I am working here since two years.",
    natural: "I have been working here for two years.",
    explanation: "Time ki length (two years, six months) ke saath 'for' lagao. 'Since' sirf starting point ke saath: since 2023, since Monday.",
  },
  Fluency: {
    id: "starter-fillers", kind: "Fluency", title: "Pause instead of filler words", source: "starter",
    avoid: "Basically, actually, I am, like, working on one project.",
    natural: "I'm working on a project. It's about online payments.",
    explanation: "'Basically' aur 'actually' baar baar bolne se confidence kam lagta hai. Ek chhota sa pause lo, pause natural lagta hai.",
  },
  Phrasing: {
    id: "starter-revert", kind: "Phrasing", title: "'Reply', not 'revert back'", source: "starter",
    avoid: "Please revert back by evening.",
    natural: "Please reply by this evening.",
    explanation: "'Revert' ka matlab hai pehle jaisi state mein wapas jaana. Jawab ke liye 'reply' ya 'get back to me' bolo.",
  },
};

const LINKING: Lesson = {
  id: "starter-linking", kind: "Fluency", title: "Join ideas with linking words", source: "starter",
  avoid: "I went to office. I had meeting. I came home.",
  natural: "First I went to the office, then I had a meeting, and after that I came home.",
  explanation: "Chhote alag sentences ki jagah 'first', 'then', 'after that' se ideas jodo. Baat smooth lagti hai.",
};

const GRAMMAR_TYPES = new Set(["grammar", "tense", "article", "preposition"]);
const PHRASING_TYPES = new Set(["word_choice", "unnatural_phrasing", "hindi_word"]);

function fromPattern(kind: LessonKind, p: MistakePattern): Lesson {
  return {
    id: `pattern-${kind}-${p.rule || p.original}`.toLowerCase().replace(/\s+/g, "-"),
    kind, source: "yours",
    title: p.rule ? p.rule.charAt(0).toUpperCase() + p.rule.slice(1) : `“${p.corrected}”`,
    avoid: p.original, natural: p.corrected,
    explanation: p.explanation || "Ye galti tumhari pichhli calls mein baar baar aayi hai.",
  };
}

/** Three lessons (Grammar, Fluency, Phrasing) from the learner's recurring mistakes, with starter fallbacks. */
export function recommendLessons(progress: ProgressResponse | null): Lesson[] {
  const patterns = (progress?.patterns ?? []).filter((p) => p.trend !== "improving");
  const grammar = patterns.find((p) => GRAMMAR_TYPES.has(p.type));
  const phrasing = patterns.find((p) => PHRASING_TYPES.has(p.type));
  const lastCall = progress?.per_call.at(-1);
  const fluency = lastCall && (lastCall.fillers_per_sentence ?? 0) < 1 ? LINKING : STARTER.Fluency;
  return [
    grammar ? fromPattern("Grammar", grammar) : STARTER.Grammar,
    fluency,
    phrasing ? fromPattern("Phrasing", phrasing) : STARTER.Phrasing,
  ];
}

// ---------------------------------------------------------------- links and labels
export function callHref(opts: { mode: CallMode; scenario?: string; level?: Level; topic?: string; prompt?: string }) {
  const q = new URLSearchParams({ mode: opts.mode });
  if (opts.scenario) q.set("scenario", opts.scenario);
  if (opts.level) q.set("level", opts.level);
  if (opts.topic) q.set("topic", opts.topic);
  if (opts.prompt) q.set("prompt", opts.prompt);
  return `/call?${q.toString()}`;
}

export const MODE_LABEL: Record<CallMode, string> = { free: "Free talk", sprint: "60s sprint", mission: "Mission" };

export function sessionTitle(mode: CallMode, scenario: string, topic: string | null): string {
  if (mode === "mission") return MISSIONS.find((m) => m.scenario === scenario)?.title ?? "Mission";
  if (mode === "sprint") return topic ? `Sprint · ${topic}` : "60-second sprint";
  return topic ? `Free talk · ${topic}` : scenario === "free_talk" ? "Free talk" : scenario.replace(/_/g, " ");
}

export function greeting(name: string | undefined, now = new Date()): string {
  const h = now.getHours();
  const part = h < 5 ? "Up late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  const first = (name ?? "").trim().split(/\s+/)[0];
  return first ? `${part}, ${first}.` : `${part}.`;
}

export const formatDuration = (secs: number) =>
  secs >= 60 ? `${Math.floor(secs / 60)}m ${String(secs % 60).padStart(2, "0")}s` : `${secs}s`;
