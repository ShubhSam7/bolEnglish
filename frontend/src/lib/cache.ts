/**
 * The last good copy of the learner's data in localStorage, so pages render at once on return visits while fresh
 * data loads (stale-while-revalidate). Keys: bol.cache.<userId>.<name>. Every access tolerates a missing or full
 * localStorage (private mode): the cache is a convenience, never the source of truth. Never cache /api/ice or
 * /api/offer.
 */

const PREFIX = "bol.cache.";
const EVENT = "bol:cache";

export const cacheKey = (userId: string, name: string) => `${PREFIX}${userId}.${name}`;

export function readRaw(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeCache(userId: string, name: string, value: unknown, notify = false): void {
  try {
    localStorage.setItem(cacheKey(userId, name), JSON.stringify(value));
    if (notify) window.dispatchEvent(new Event(EVENT));
  } catch { /* full or unavailable: skip */ }
}

export function dropCache(userId: string, name: string): void {
  try {
    localStorage.removeItem(cacheKey(userId, name));
    window.dispatchEvent(new Event(EVENT));
  } catch { /* unavailable */ }
}

/** On sign-out: forget everything cached for this learner. */
export function clearUserCache(userId: string): void {
  try {
    const prefix = `${PREFIX}${userId}.`;
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k?.startsWith(prefix)) localStorage.removeItem(k);
    }
    window.dispatchEvent(new Event(EVENT));
  } catch { /* unavailable */ }
}

export function subscribeCache(onChange: () => void): () => void {
  window.addEventListener(EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}
