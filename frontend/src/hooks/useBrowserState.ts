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
