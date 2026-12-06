"use client";

import { useCallback, useEffect, useEffectEvent, useState, useSyncExternalStore } from "react";
import { api } from "./api";

/**
 * Keyed async state. State is only set from async callbacks; "loading" is derived (the stored
 * result belongs to a different key), so there are no synchronous setState calls inside effects.
 * `stale` keeps the previous result available while a new key loads (smooth live previews).
 */
export function useAsync<T>(key: string | null, fn: () => Promise<T>) {
  const [state, setState] = useState<{ key: string | null; data?: T; error?: string }>({ key: null });
  const run = useEffectEvent(fn);
  useEffect(() => {
    if (key === null) return;
    let alive = true;
    run()
      .then((data) => { if (alive) setState({ key, data }); })
      .catch((e: Error) => { if (alive) setState({ key, error: e.message }); });
    return () => { alive = false; };
  }, [key]);
  const current = key !== null && state.key === key;
  return {
    data: current ? state.data : undefined,
    error: current ? state.error ?? null : null,
    loading: key !== null && !current,
    stale: state.data,
  };
}

/** GET a JSON endpoint: { data, error, loading, reload }. */
export function useApi<T>(path: string | null) {
  const [tick, setTick] = useState(0);
  const r = useAsync<T>(path === null ? null : `${path}#${tick}`, () => api<T>(path as string));
  const reload = useCallback(() => setTick((t) => t + 1), []);
  // keep showing the previous data during a reload of the same path
  return { data: r.data ?? (r.loading ? r.stale : undefined), error: r.error, loading: r.loading, reload };
}

/** Debounced value (used for live preview while editing rules). */
export function useDebounced<T>(value: T, ms = 400): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

// ---------------------------------------------------------------- localStorage-backed state
const listeners = new Set<() => void>();
function subscribe(cb: () => void) {
  listeners.add(cb);
  window.addEventListener("storage", cb);
  return () => { listeners.delete(cb); window.removeEventListener("storage", cb); };
}

/** localStorage-backed state via useSyncExternalStore (server snapshot = fallback, no hydration mismatch). */
export function useStored<T>(key: string, fallback: T) {
  const raw = useSyncExternalStore(subscribe, () => localStorage.getItem(key), () => null);
  let value = fallback;
  if (raw !== null) {
    try { value = JSON.parse(raw) as T; } catch { /* keep fallback */ }
  }
  const setValue = useCallback((next: T | ((prev: T) => T)) => {
    const cur = localStorage.getItem(key);
    let prev = fallback;
    if (cur !== null) { try { prev = JSON.parse(cur) as T; } catch { /* ignore */ } }
    const v = typeof next === "function" ? (next as (p: T) => T)(prev) : next;
    localStorage.setItem(key, JSON.stringify(v));
    listeners.forEach((l) => l());
  }, [key, fallback]);
  return [value, setValue] as const;
}
