/**
 * Day & Night. CSS values live in globals.css; this file holds the names, the water colours for
 * CausticsCanvas, and a tiny external store over <html data-theme> + localStorage.
 */

export const THEMES = [
  { id: "day", name: "Day" },
  { id: "night", name: "Night" },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];
export const DEFAULT_THEME: ThemeId = "night";
export const THEME_KEY = "bol.theme";

const IDS: readonly string[] = THEMES.map((t) => t.id);
export const isTheme = (v: unknown): v is ThemeId => typeof v === "string" && IDS.includes(v);

/** Themes from the earlier five-theme switcher, mapped to the nearest of the two. */
const LEGACY: Record<string, ThemeId> = { obsidian: "night", midnight: "night", cobalt: "day", matcha: "day", paper: "day" };

/** The water under the studio, per theme: floor colour, caustic light, ripple highlight, light strength. */
export const WATER: Record<ThemeId, { floor: string; light: string; ripple: string; strength: number }> = {
  day: { floor: "#CDE5E4", light: "#FFFFFF", ripple: "#FFFFFF", strength: 0.95 },
  night: { floor: "#06201F", light: "#3EA89D", ripple: "#67E8D8", strength: 0.7 },
};

/**
 * Runs in <head> before the first paint, so Day never flashes Night (or the other way round). Kept
 * dependency-free and tiny; it must match isTheme/THEME_KEY/LEGACY above. data-theme-chosen marks a theme the
 * learner picked themselves (the landing page shows Day until then).
 */
export const THEME_INIT_SCRIPT = `(function(){var d=document.documentElement,t=null;try{t=localStorage.getItem(`
  + `${JSON.stringify(THEME_KEY)})}catch(e){}var l=${JSON.stringify(LEGACY)};if(l[t])t=l[t];`
  + `if(${JSON.stringify(IDS)}.indexOf(t)<0){t=${JSON.stringify(DEFAULT_THEME)}}else{d.dataset.themeChosen="1"}`
  + `d.dataset.theme=t})()`;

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
  bg: "#051312", surface: "#081C1B", text: "#ECFDFB", muted: "#7FA5A1", accent: "#3EA89D", correction: "#FB7185",
};

export interface ThemeSnapshot {
  theme: ThemeId;
  /** True once the learner has picked a theme (stored), false while it is the default. */
  chosen: boolean;
  colors: ThemeColors;
}

const EVENT = "bol:theme";
let cached: ThemeSnapshot | null = null;

function read(): ThemeSnapshot {
  const attr = document.documentElement.dataset.theme;
  const theme = isTheme(attr) ? attr : DEFAULT_THEME;
  const chosen = document.documentElement.dataset.themeChosen === "1";
  if (cached?.theme === theme && cached.chosen === chosen) return cached;
  const css = getComputedStyle(document.documentElement);
  const v = (name: string, fb: string) => css.getPropertyValue(name).trim() || fb;
  cached = {
    theme,
    chosen,
    colors: {
      bg: v("--bg", FALLBACK_COLORS.bg), surface: v("--surface", FALLBACK_COLORS.surface),
      text: v("--text", FALLBACK_COLORS.text), muted: v("--muted", FALLBACK_COLORS.muted),
      accent: v("--accent", FALLBACK_COLORS.accent), correction: v("--correction", FALLBACK_COLORS.correction),
    },
  };
  return cached;
}

const SERVER_SNAPSHOT: ThemeSnapshot = { theme: DEFAULT_THEME, chosen: false, colors: FALLBACK_COLORS };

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
    document.documentElement.dataset.themeChosen = "1";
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
