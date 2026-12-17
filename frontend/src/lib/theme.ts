/**
 * The five themes. CSS values live in globals.css; this file holds their names, the swatch colours shown in
 * the switcher, and a tiny external store over <html data-theme> + localStorage.
 */

export const THEMES = [
  { id: "obsidian", name: "Obsidian Titanium", bg: "#0A0B0D", accent: "#10B981" },
  { id: "midnight", name: "Midnight Slate", bg: "#0B1120", accent: "#F59E0B" },
  { id: "cobalt", name: "Swiss Cobalt", bg: "#F8F8F6", accent: "#1D4ED8" },
  { id: "matcha", name: "Matcha & Oat", bg: "#F3F4EE", accent: "#3F6212" },
  { id: "paper", name: "Warm Paper", bg: "#F7F6F2", accent: "#0F766E" },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];
export const DEFAULT_THEME: ThemeId = "obsidian";
export const THEME_KEY = "bol.theme";

const IDS: readonly string[] = THEMES.map((t) => t.id);
export const isTheme = (v: unknown): v is ThemeId => typeof v === "string" && IDS.includes(v);

/**
 * Runs in <head> before the first paint, so a light theme never flashes dark (or the other way round).
 * Kept dependency-free and tiny; it must match isTheme/THEME_KEY above.
 */
export const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem(${JSON.stringify(THEME_KEY)});`
  + `if(${JSON.stringify(IDS)}.indexOf(t)<0)t=${JSON.stringify(DEFAULT_THEME)};`
  + `document.documentElement.dataset.theme=t}catch(e){document.documentElement.dataset.theme=`
  + `${JSON.stringify(DEFAULT_THEME)}}})()`;

/** Resolved colours of the active theme, for canvas drawing (CSS variables don't reach a 2D context). */
export interface ThemeColors {
  bg: string;
  surface: string;
  text: string;
  muted: string;
  accent: string;
  correction: string;
}

const FALLBACK_COLORS: ThemeColors = {
  bg: "#0A0B0D", surface: "#121417", text: "#F4F4F5", muted: "#8E929B", accent: "#10B981", correction: "#F87171",
};

export interface ThemeSnapshot {
  theme: ThemeId;
  colors: ThemeColors;
}

const EVENT = "bol:theme";
let cached: ThemeSnapshot | null = null;

function read(): ThemeSnapshot {
  const attr = document.documentElement.dataset.theme;
  const theme = isTheme(attr) ? attr : DEFAULT_THEME;
  if (cached?.theme === theme) return cached;
  const css = getComputedStyle(document.documentElement);
  const v = (name: string, fb: string) => css.getPropertyValue(name).trim() || fb;
  cached = {
    theme,
    colors: {
      bg: v("--bg", FALLBACK_COLORS.bg), surface: v("--surface", FALLBACK_COLORS.surface),
      text: v("--text", FALLBACK_COLORS.text), muted: v("--muted", FALLBACK_COLORS.muted),
      accent: v("--accent", FALLBACK_COLORS.accent), correction: v("--correction", FALLBACK_COLORS.correction),
    },
  };
  return cached;
}

const SERVER_SNAPSHOT: ThemeSnapshot = { theme: DEFAULT_THEME, colors: FALLBACK_COLORS };

export const themeStore = {
  subscribe(onChange: () => void) {
    window.addEventListener(EVENT, onChange);
    window.addEventListener("storage", onChange);
    return () => {
      window.removeEventListener(EVENT, onChange);
      window.removeEventListener("storage", onChange);
    };
  },
  getSnapshot: read,
  getServerSnapshot: () => SERVER_SNAPSHOT,
  set(theme: ThemeId) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(THEME_KEY, theme); } catch { /* private mode: theme just won't persist */ }
    window.dispatchEvent(new Event(EVENT));
  },
};

/** "#10B981" or "rgb(...)" -> "rgba(r, g, b, alpha)" for canvas strokes. */
export function withAlpha(color: string, alpha: number): string {
  const hex = color.match(/^#([0-9a-f]{6})$/i);
  if (hex) {
    const n = parseInt(hex[1], 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
  }
  const rgb = color.match(/rgba?\(([^)]+)\)/i);
  if (rgb) {
    const [r, g, b] = rgb[1].split(/[\s,/]+/).filter(Boolean);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }
  return color;
}
