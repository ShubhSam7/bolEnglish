"use client";

import { useCallback, useSyncExternalStore } from "react";

/**
 * Browser-only values read through useSyncExternalStore: the server (prerender) and the first
 * client render agree on the fallback, then the real value takes over without a hydration mismatch.
 */

const LOCAL_EVENT = "bol:local-storage";

/** A boolean saved in localStorage ("1" / "0"), shared by every component that reads the key. */
export function useStoredFlag(key: string, fallback = false): [boolean, (next: boolean) => void] {
  const subscribe = useCallback((onChange: () => void) => {
    window.addEventListener("storage", onChange);
    window.addEventListener(LOCAL_EVENT, onChange);
    return () => {
      window.removeEventListener("storage", onChange);
      window.removeEventListener(LOCAL_EVENT, onChange);
    };
  }, []);
  const value = useSyncExternalStore(
    subscribe,
    () => {
      const v = localStorage.getItem(key);
      return v === null ? fallback : v === "1";
    },
    () => fallback,
  );
  const set = useCallback((next: boolean) => {
    localStorage.setItem(key, next ? "1" : "0");
    window.dispatchEvent(new Event(LOCAL_EVENT));
  }, [key]);
  return [value, set];
}

/** True while the media query matches (false during prerender). */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback((onChange: () => void) => {
    const mql = window.matchMedia(query);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [query]);
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches, () => false);
}

/** A set of strings saved in localStorage as JSON (e.g. lessons marked practised). */
export function useStoredSet(key: string): [ReadonlySet<string>, (id: string, on: boolean) => void] {
  const subscribe = useCallback((onChange: () => void) => {
    window.addEventListener("storage", onChange);
    window.addEventListener(LOCAL_EVENT, onChange);
    return () => {
      window.removeEventListener("storage", onChange);
      window.removeEventListener(LOCAL_EVENT, onChange);
    };
  }, []);
  // The raw string is the snapshot (stable between reads); it is parsed below.
  const raw = useSyncExternalStore(subscribe, () => localStorage.getItem(key) ?? "[]", () => "[]");
  const value = parseSet(raw);
  const set = useCallback((id: string, on: boolean) => {
    const next = new Set(parseSet(localStorage.getItem(key) ?? "[]"));
    if (on) next.add(id); else next.delete(id);
    localStorage.setItem(key, JSON.stringify([...next]));
    window.dispatchEvent(new Event(LOCAL_EVENT));
  }, [key]);
  return [value, set];
}

const parsed = new Map<string, ReadonlySet<string>>();
function parseSet(raw: string): ReadonlySet<string> {
  let v = parsed.get(raw);
  if (!v) {
    try {
      const arr = JSON.parse(raw);
      v = new Set(Array.isArray(arr) ? arr.filter((x): x is string => typeof x === "string") : []);
    } catch {
      v = new Set();
    }
    parsed.set(raw, v);
  }
  return v;
}

/** A string saved in localStorage (e.g. the chosen tutor), shared by every component that reads the key. */
export function useStoredString(key: string, fallback: string): [string, (next: string) => void] {
  const subscribe = useCallback((onChange: () => void) => {
    window.addEventListener("storage", onChange);
    window.addEventListener(LOCAL_EVENT, onChange);
    return () => {
      window.removeEventListener("storage", onChange);
      window.removeEventListener(LOCAL_EVENT, onChange);
    };
  }, []);
  const value = useSyncExternalStore(subscribe, () => localStorage.getItem(key) ?? fallback, () => fallback);
  const set = useCallback((next: string) => {
    localStorage.setItem(key, next);
    window.dispatchEvent(new Event(LOCAL_EVENT));
  }, [key]);
  return [value, set];
}
