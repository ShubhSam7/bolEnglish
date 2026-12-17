"use client";

import { AudioLines, ChartLine, CircleUser, House, LogOut, Moon, Sun, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { ThemeSwitcher, useTheme } from "@/components/ThemeProvider";
import { signOut, useSession } from "@/lib/auth-client";
import { clearUserCache } from "@/lib/cache";

const NAV = [
  { href: "/", label: "Practice", icon: House },
  { href: "/call", label: "Live Call", icon: AudioLines },
  { href: "/progress", label: "Progress", icon: ChartLine },
] as const;

function isActive(pathname: string, href: string) {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`) || (href === "/progress" && pathname.startsWith("/report"));
}

function useSignOut() {
  const router = useRouter();
  const { data } = useSession();
  return async () => {
    if (data?.user.id) clearUserCache(data.user.id);   // nothing of this learner stays on a shared phone
    await signOut();
    router.replace("/");
    router.refresh();
  };
}

/** Brand lockup: a small teal square (a tile of pool floor) and the name. */
export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <Link href="/" className={`flex items-center gap-2.5 text-[17px] font-semibold leading-none tracking-[-0.02em] text-ink ${className}`}>
      <span aria-hidden className="h-3.5 w-3.5 rounded-[4px] bg-accent shadow-[inset_0_0_0_1px_rgba(255,255,255,0.18)]" />
      BolEnglish
    </Link>
  );
}

function Rail({ locked }: { locked: boolean }) {
  const pathname = usePathname();
  const { data } = useSession();
  const doSignOut = useSignOut();
  const user = data?.user;

  return (
    <aside className="fixed inset-y-0 left-0 z-30 hidden h-dvh w-[228px] flex-col border-r border-hairline bg-surface md:flex">
      <div className="px-6 pb-8 pt-7">
        <Wordmark />
        <p className="mt-2.5 font-mono text-[10px] uppercase tracking-[0.14em] text-faint">Spoken English studio</p>
      </div>

      <nav aria-label="Main" className="flex flex-col gap-0.5 px-3">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = isActive(pathname, href);
          const off = locked && !active;
          return (
            <Link key={href} href={off ? "#" : href} aria-current={active ? "page" : undefined}
                  aria-disabled={off || undefined} tabIndex={off ? -1 : undefined}
                  onClick={(e) => { if (off) e.preventDefault(); }}
                  title={off ? "End the call first" : undefined}
                  className={`flex h-10 items-center gap-3 rounded-lg px-3 text-sm transition-colors ${
                    active ? "bg-accent-soft font-medium text-ink"
                      : off ? "cursor-not-allowed text-faint opacity-50" : "text-muted hover:bg-hover hover:text-ink"
                  }`}>
              <Icon size={17} strokeWidth={1.75} className={active ? "text-accent" : ""} />
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="mt-auto space-y-5 border-t border-hairline px-6 py-5">
        <div>
          <p className="mb-2.5 font-mono text-[10px] uppercase tracking-[0.14em] text-faint">Theme</p>
          <ThemeSwitcher />
        </div>
        {user && (
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="truncate text-sm text-ink">{user.name}</p>
              <p className="truncate text-xs text-faint">{user.email}</p>
            </div>
            <button type="button" onClick={doSignOut} disabled={locked} aria-label="Sign out" title="Sign out"
                    className="rounded-md p-2 text-faint transition-colors hover:bg-hover hover:text-ink disabled:opacity-40">
              <LogOut size={16} strokeWidth={1.75} />
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}

function MobileBar({ locked }: { locked: boolean }) {
  const pathname = usePathname();
  const { data } = useSession();
  const doSignOut = useSignOut();
  const [sheet, setSheet] = useState(false);
  const { theme, setTheme } = useTheme();
  const user = data?.user;

  return (
    <>
      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-30 grid h-[calc(4rem+env(safe-area-inset-bottom))] grid-cols-5 border-t border-hairline bg-surface pb-[env(safe-area-inset-bottom)] md:hidden">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = isActive(pathname, href);
          const off = locked && !active;
          return (
            <Link key={href} href={off ? "#" : href} aria-current={active ? "page" : undefined}
                  onClick={(e) => { if (off) e.preventDefault(); }}
                  className={`flex flex-col items-center justify-center gap-1 text-[11px] ${
                    active ? "text-ink" : off ? "text-faint opacity-50" : "text-muted"
                  }`}>
              <Icon size={19} strokeWidth={1.75} className={active ? "text-accent" : ""} />
              {label.split(" ")[0]}
            </Link>
          );
        })}
        <button type="button" onClick={() => setTheme(theme === "day" ? "night" : "day")}
                aria-label={theme === "day" ? "Switch to Night" : "Switch to Day"}
                className="flex flex-col items-center justify-center gap-1 text-[11px] text-muted">
          {theme === "day" ? <Moon size={19} strokeWidth={1.75} /> : <Sun size={19} strokeWidth={1.75} />}
          {theme === "day" ? "Night" : "Day"}
        </button>
        <button type="button" onClick={() => setSheet(true)} disabled={locked}
                className="flex flex-col items-center justify-center gap-1 text-[11px] text-muted disabled:opacity-50">
          <CircleUser size={19} strokeWidth={1.75} /> You
        </button>
      </nav>

      {sheet && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Account and theme">
          <button type="button" aria-label="Close" onClick={() => setSheet(false)}
                  className="absolute inset-0 bg-black/40" />
          <div className="animate-card-in absolute inset-x-0 bottom-0 rounded-t-2xl border-t border-hairline bg-surface px-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] pt-5">
            <div className="flex items-center justify-between">
              <p className="display text-2xl">You</p>
              <button type="button" onClick={() => setSheet(false)} aria-label="Close"
                      className="rounded-md p-2 text-faint hover:text-ink"><X size={18} /></button>
            </div>
            {user && (
              <div className="mt-3">
                <p className="text-sm">{user.name}</p>
                <p className="text-xs text-faint">{user.email}</p>
              </div>
            )}
            <p className="mb-2.5 mt-6 font-mono text-[10px] uppercase tracking-[0.14em] text-faint">Theme</p>
            <ThemeSwitcher />
            <button type="button" onClick={doSignOut}
                    className="mt-7 flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-hairline text-sm text-muted hover:text-ink">
              <LogOut size={16} /> Sign out
            </button>
          </div>
        </div>
      )}
    </>
  );
}

/**
 * The signed-in frame: a full-height left rail on desktop (no top bar) and a bottom tab bar on phones.
 * `locked` keeps the learner on the page while a call is live (navigating away would hang up).
 */
export function AppShell({ children, locked = false, scroll = true }: {
  children: ReactNode; locked?: boolean; scroll?: boolean;
}) {
  return (
    <div className="h-dvh">
      <Rail locked={locked} />
      <main className={`h-dvh pb-[calc(4rem+env(safe-area-inset-bottom))] md:pb-0 md:pl-[228px] ${scroll ? "scroll-quiet overflow-y-auto" : "overflow-hidden"}`}>
        {children}
      </main>
      <MobileBar locked={locked} />
    </div>
  );
}
