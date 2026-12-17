"use client";

import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import { useSession } from "@/lib/auth-client";
import { cacheKey, readRaw, subscribeCache, writeCache } from "@/lib/cache";

function parse<T>(raw: string | null): T | null {
  if (!raw) return null;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

/**
 * Stale-while-revalidate: `data` is the cached copy at once (if any), then the fresh result of `fetcher` when it
 * arrives, which is also saved for next time. `name` null = nothing to load. `cacheIf` decides whether a fresh
 * value may be saved (e.g. only finished calls' reports).
 */
export function useCachedResource<T>(name: string | null, fetcher: () => Promise<T>,
                                     cacheIf?: (value: T) => boolean) {
  const { data: session } = useSession();
  const userId = session?.user.id;
  const key = name && userId ? cacheKey(userId, name) : null;

  // The raw string is the snapshot (stable between reads); the server render and first paint agree on null.
  const raw = useSyncExternalStore(subscribeCache, () => (key ? readRaw(key) : null), () => null);
  const cached = useMemo(() => parse<T>(raw), [raw]);

  const [fresh, setFresh] = useState<{ name: string; value: T } | null>(null);
  const [error, setError] = useState<{ name: string; error: Error } | null>(null);
  const fetcherRef = useRef(fetcher);
  const cacheIfRef = useRef(cacheIf);
  useEffect(() => {
    fetcherRef.current = fetcher;
    cacheIfRef.current = cacheIf;
  });

  useEffect(() => {
    if (!name) return;
    let live = true;
    fetcherRef.current()
      .then((value) => { if (live) setFresh({ name, value }); })
      .catch((e: unknown) => { if (live) setError({ name, error: e instanceof Error ? e : new Error(String(e)) }); });
    return () => { live = false; };
  }, [name]);

  // Save the fresh value once we know whose it is (the session may arrive after the data).
  useEffect(() => {
    if (!userId || !fresh || fresh.name !== name) return;
    if (cacheIfRef.current && !cacheIfRef.current(fresh.value)) return;
    writeCache(userId, fresh.name, fresh.value);
  }, [userId, fresh, name]);

  const current = fresh && fresh.name === name ? fresh.value : null;
  return {
    data: current ?? cached,
    /** True once this visit's request has answered (the data is not just the cached copy). */
    isFresh: current !== null,
    error: error && error.name === name ? error.error : null,
  };
}
