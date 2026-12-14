"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { signIn, signUp } from "@/lib/auth-client";

type Mode = "signin" | "signup";

const field = "h-11 w-full rounded-lg border border-hairline bg-surface px-3.5 text-[15px] outline-none transition-colors placeholder:text-faint focus:border-hairline-strong";

/** Where to go after signing in: the page the visitor wanted, never an outside URL. */
function nextPath(): string {
  const next = new URLSearchParams(window.location.search).get("next") ?? "/";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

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
    <main className="flex h-screen items-center justify-center px-5">
      <div className="w-full max-w-sm">
        <p className="font-mono text-[11px] uppercase tracking-widest text-faint">BolEnglish</p>
        <h1 className="mt-2 text-2xl font-medium">{mode === "signup" ? "Create your account" : "Welcome back"}</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Your tutor remembers your calls and mistakes from the last 30 days, so it can track your progress.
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
          {error && <p className="text-sm text-rose-300/90" role="alert">{error}</p>}
          <button type="submit" disabled={busy}
                  className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-ink text-sm font-medium text-canvas transition-opacity disabled:opacity-50">
            {busy && <Loader2 size={16} className="animate-spin" />}
            {mode === "signup" ? "Create account" : "Sign in"}
          </button>
        </form>

        <p className="mt-6 text-sm text-muted">
          {mode === "signup" ? "Already have an account?" : "New here?"}{" "}
          <button type="button" className="text-ink underline-offset-4 hover:underline"
                  onClick={() => { setMode(mode === "signup" ? "signin" : "signup"); setError(null); }}>
            {mode === "signup" ? "Sign in" : "Create an account"}
          </button>
        </p>
      </div>
    </main>
  );
}
