"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Wordmark } from "@/components/AppShell";
import { CausticsCanvas } from "@/components/CausticsCanvas";
import { ThemeSwitcher, useTheme } from "@/components/ThemeProvider";
import { signIn, signUp } from "@/lib/auth-client";

type Mode = "signin" | "signup";

const field = "h-11 w-full rounded-xl border border-hairline bg-canvas px-3.5 text-[15px] text-ink outline-none transition-colors placeholder:text-faint focus:border-accent";

/** Where to go after signing in: the page the visitor wanted, never an outside URL. */
function nextPath(): string {
  const next = new URLSearchParams(window.location.search).get("next") ?? "/";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

const POINTS = [
  ["Speak, don't type", "A real voice call with a tutor who answers in about a second."],
  ["Mistakes logged quietly", "Corrections wait for the scorecard, so the conversation keeps flowing."],
  ["It remembers you", "Your recurring mistakes from the last 30 days shape every call."],
];

export default function LoginPage() {
  const router = useRouter();
  const { theme } = useTheme();
  const [mode, setMode] = useState<Mode>("signin");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const res = mode === "signup"
      ? await signUp.email({ name: name.trim(), email: email.trim(), password })
      : await signIn.email({ email: email.trim(), password });
    setBusy(false);
    if (res.error) {
      setError(res.error.message ?? "Something went wrong. Please try again.");
      return;
    }
    router.replace(nextPath());
    router.refresh();
  };

  return (
    <div className="scroll-quiet relative h-dvh overflow-y-auto">
      {/* The pool floor behind everything; the card floats above it. */}
      <div className="fixed inset-0">
        <CausticsCanvas theme={theme} interactive />
      </div>

      <header className="relative z-10 flex items-center justify-between px-6 py-5 sm:px-10">
        <Wordmark />
        <ThemeSwitcher />
      </header>

      <main className="relative z-10 flex min-h-[calc(100%-5rem)] items-center justify-center px-5 pb-12 pt-4">
        <div className="float-pill w-full max-w-[420px] rounded-[20px] border border-hairline bg-surface/95 p-7 backdrop-blur-[2px] sm:p-9">
          <p className="section-index">{mode === "signup" ? "01 · New account" : "01 · Sign in"}</p>
          <h1 className="display mt-3 text-[34px] leading-[1.05]">
            {mode === "signup" ? <>Start <span className="accent-serif text-accent">speaking</span>.</> : <>Welcome <span className="accent-serif text-accent">back</span>.</>}
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            {mode === "signup" ? "Two minutes to set up, then your first call." : "Sign in to continue your practice."}
          </p>

          <form onSubmit={submit} className="mt-7 space-y-3">
            {mode === "signup" && (
              <input className={field} placeholder="Your name" autoComplete="name" required value={name}
                     onChange={(e) => setName(e.target.value)} />
            )}
            <input className={field} type="email" placeholder="Email" autoComplete="email" required value={email}
                   onChange={(e) => setEmail(e.target.value)} />
            <input className={field} type="password" placeholder={mode === "signup" ? "Password (8+ characters)" : "Password"}
                   autoComplete={mode === "signup" ? "new-password" : "current-password"} required minLength={8}
                   value={password} onChange={(e) => setPassword(e.target.value)} />
            {error && <p className="text-sm text-correction" role="alert">{error}</p>}
            <button type="submit" disabled={busy}
                    className="flex h-11 w-full items-center justify-center gap-2 rounded-full bg-cta text-sm font-medium text-on-cta transition-opacity hover:opacity-90 disabled:opacity-50">
              {busy && <Loader2 size={16} className="animate-spin" />}
              {mode === "signup" ? "Create account" : "Sign in"}
            </button>
          </form>

          <p className="mt-6 text-sm text-muted">
            {mode === "signup" ? "Already have an account?" : "New here?"}{" "}
            <button type="button" className="text-ink underline decoration-hairline-strong underline-offset-4 hover:decoration-accent"
                    onClick={() => { setMode(mode === "signup" ? "signin" : "signup"); setError(null); }}>
              {mode === "signup" ? "Sign in" : "Create an account"}
            </button>
          </p>

          <ul className="mt-8 space-y-3 border-t border-hairline pt-5">
            {POINTS.map(([title, body]) => (
              <li key={title} className="text-xs leading-relaxed text-muted">
                <span className="font-medium text-ink">{title}.</span> {body}
              </li>
            ))}
          </ul>
        </div>
      </main>
    </div>
  );
}
