"use client";

import { createContext, useCallback, useContext, useMemo, useSyncExternalStore, type ReactNode } from "react";

import { THEMES, themeStore, type ThemeColors, type ThemeId } from "@/lib/theme";

interface ThemeContextValue {
  theme: ThemeId;
  setTheme: (t: ThemeId) => void;
  /** The active theme's resolved colours, for canvas drawing. */
  colors: ThemeColors;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

/** Theme state shared by the switcher and the canvas visualiser (the attribute itself is set in <head>). */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const snap = useSyncExternalStore(themeStore.subscribe, themeStore.getSnapshot, themeStore.getServerSnapshot);
  const setTheme = useCallback((t: ThemeId) => themeStore.set(t), []);
  const value = useMemo(() => ({ theme: snap.theme, colors: snap.colors, setTheme }), [snap, setTheme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside <ThemeProvider>");
  return ctx;
}

/** Five round swatches; each shows its theme's background with its accent as a dot. */
export function ThemeSwitcher({ className = "" }: { className?: string }) {
  const { theme, setTheme } = useTheme();
  return (
    <div role="radiogroup" aria-label="Theme" className={`flex items-center gap-2 ${className}`}>
      {THEMES.map((t) => {
        const active = t.id === theme;
        return (
          <button key={t.id} type="button" role="radio" aria-checked={active} title={t.name} aria-label={t.name}
                  onClick={() => setTheme(t.id)}
                  className={`relative flex h-6 w-6 items-center justify-center rounded-full border transition-[box-shadow] ${
                    active ? "border-ink/60 shadow-[0_0_0_2px_var(--bg),0_0_0_3px_var(--accent)]" : "border-hairline-strong"
                  }`}
                  style={{ background: t.bg }}>
            <span className="h-2 w-2 rounded-full" style={{ background: t.accent }} />
          </button>
        );
      })}
    </div>
  );
}
