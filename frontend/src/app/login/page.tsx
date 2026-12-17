"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Wordmark } from "@/components/AppShell";
import { ThemeSwitcher } from "@/components/ThemeProvider";
import { signIn, signUp } from "@/lib/auth-client";

type Mode = "signin" | "signup";

const field = "h-11 w-full rounded-lg border border-hairline bg-surface px-3.5 text-[15px] text-ink outline-none transition-colors placeholder:text-faint focus:border-accent";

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
    <div className="scroll-quiet grid h-screen overflow-y-auto md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <section className="hidden flex-col justify-between border-r border-hairline bg-surface px-12 py-10 md:flex">
        <Wordmark />
        <div className="max-w-md">
          <h2 className="font-serif text-[52px] leading-[1.02] tracking-tight">
            Practise English the way you <span className="italic text-accent">actually</span> speak.
          </h2>
          <ul className="mt-10 space-y-6">
            {POINTS.map(([title, body]) => (
              <li key={title} className="border-t border-hairline pt-4">
                <p className="text-sm font-medium">{title}</p>
                <p className="mt-1 text-sm leading-relaxed text-muted">{body}</p>
              </li>
            ))}
          </ul>
        </div>
        <ThemeSwitcher />
      </section>

      <main className="flex min-h-full flex-col justify-center px-6 py-12 sm:px-12">
        <div className="mx-auto w-full max-w-sm">
          <Wordmark className="md:hidden" />
          <h1 className="mt-8 font-serif text-4xl leading-tight md:mt-0">
            {mode === "signup" ? "Create your account" : "Welcome back"}
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            {mode === "signup" ? "Two minutes to set up, then your first call." : "Sign in to continue your practice."}
          </p>

          <form onSubmit={submit} className="mt-8 space-y-3">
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
                    className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-accent text-sm font-medium text-on-accent transition-opacity hover:opacity-90 disabled:opacity-50">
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
          <ThemeSwitcher className="mt-12 md:hidden" />
        </div>
      </main>
    </div>
  );
}
