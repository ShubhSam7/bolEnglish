"use client";

import { Moon, Sun } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useSyncExternalStore, type ReactNode } from "react";

import { THEMES, themeStore, type ThemeColors, type ThemeId } from "@/lib/theme";

interface ThemeContextValue {
  theme: ThemeId;
  /** False until the learner picks a theme themselves. */
  chosen: boolean;
  setTheme: (t: ThemeId) => void;
  /** The active theme's resolved colours, for canvas drawing. */
  colors: ThemeColors;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

/** Theme state shared by the switcher and the canvas visualiser (the attribute itself is set in <head>). */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const snap = useSyncExternalStore(themeStore.subscribe, themeStore.getSnapshot, themeStore.getServerSnapshot);
  const setTheme = useCallback((t: ThemeId) => themeStore.set(t), []);
  const value = useMemo(() => ({ theme: snap.theme, chosen: snap.chosen, colors: snap.colors, setTheme }), [snap, setTheme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside <ThemeProvider>");
  return ctx;
}

const ICONS = { day: Sun, night: Moon } as const;

/**
 * Day | Night segmented pill. `value`/`onChange` let a page show its own default (the landing page is Day until
 * the visitor picks); both default to the global theme.
 */
export function ThemeSwitcher({ className = "", compact = false, value, onChange }: {
  className?: string; compact?: boolean; value?: ThemeId; onChange?: (t: ThemeId) => void;
}) {
  const ctx = useTheme();
  const theme = value ?? ctx.theme;
  const set = onChange ?? ctx.setTheme;
  return (
    <div role="radiogroup" aria-label="Theme"
         className={`inline-flex items-center rounded-full border border-hairline bg-surface/70 p-0.5 ${className}`}>
      {THEMES.map((t) => {
        const active = t.id === theme;
        const Icon = ICONS[t.id];
        return (
          <button key={t.id} type="button" role="radio" aria-checked={active} aria-label={t.name} title={t.name}
                  onClick={() => set(t.id)}
                  className={`flex h-7 items-center gap-1.5 rounded-full text-xs transition-colors ${compact ? "w-8 justify-center" : "px-3"} ${
                    active ? "bg-subtle text-ink" : "text-muted hover:text-ink"
                  }`}>
            <Icon size={13} strokeWidth={1.75} />
            {!compact && t.name}
          </button>
        );
      })}
    </div>
  );
}
