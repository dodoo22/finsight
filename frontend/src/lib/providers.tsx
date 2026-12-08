"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import { useStored } from "./hooks";
import type { DatasetSummary, MetricDef } from "./types";

interface Meta {
  metrics: MetricDef[];
  byKey: Record<string, MetricDef>;
  dataset: (DatasetSummary & { ai: { enabled: boolean; model: string | null; provider?: string | null; mode: string }; sync_logs: unknown[] }) | null;
  error: string | null;
}

const MetaCtx = createContext<Meta>({ metrics: [], byKey: {}, dataset: null, error: null });

export function MetaProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<Meta>({ metrics: [], byKey: {}, dataset: null, error: null });
  useEffect(() => {
    Promise.all([api<{ metrics: MetricDef[] }>("/api/meta/metrics"), api<Meta["dataset"]>("/api/meta/dataset")])
      .then(([m, d]) => setMeta({ metrics: m.metrics, byKey: Object.fromEntries(m.metrics.map((x) => [x.key, x])), dataset: d, error: null }))
      .catch((e: Error) => setMeta((s) => ({ ...s, error: `無法連線到後端 API：${e.message}` })));
  }, []);
  return <MetaCtx.Provider value={meta}>{children}</MetaCtx.Provider>;
}

export const useMeta = () => useContext(MetaCtx);

// ---------------------------------------------------------------- compare tray (persisted)
interface CompareState { codes: string[]; toggle: (code: string) => void; clear: () => void; has: (c: string) => boolean }
const CompareCtx = createContext<CompareState>({ codes: [], toggle: () => {}, clear: () => {}, has: () => false });
export const MAX_COMPARE = 5;
const NO_CODES: string[] = [];

export function CompareProvider({ children }: { children: ReactNode }) {
  const [codes, setCodes] = useStored<string[]>("finsight.compare", NO_CODES);
  const toggle = useCallback((code: string) => {
    setCodes((cs) => (cs.includes(code) ? cs.filter((c) => c !== code) : cs.length >= MAX_COMPARE ? cs : [...cs, code]));
  }, [setCodes]);
  const value = useMemo(() => ({ codes, toggle, clear: () => setCodes([]), has: (c: string) => codes.includes(c) }), [codes, toggle, setCodes]);
  return <CompareCtx.Provider value={value}>{children}</CompareCtx.Provider>;
}
export const useCompare = () => useContext(CompareCtx);

// ---------------------------------------------------------------- research event logging
// Events are only stored by the backend if the user opted in (系統設定). The session id is random.
function sessionId(): string {
  let id = localStorage.getItem("finsight.session");
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem("finsight.session", id);
  }
  return id;
}

export function logEvent(event_type: string, payload: Record<string, unknown> = {}) {
  try {
    void fetch("/api/research/events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId(), event_type, payload }),
    }).catch(() => {});
  } catch { /* never block the UI */ }
}

// ---------------------------------------------------------------- appearance (theme + palette)
export type Theme = "light" | "dark";
export type Palette = "mist" | "warm" | "pastel" | "mono" | "ocean" | "sage";
export const PALETTES: { id: Palette; label: string; swatch: [string, string, string] }[] = [
  { id: "mist", label: "霧光", swatch: ["#4f93df", "#d2e5eb", "#ffffff"] },
  { id: "warm", label: "極簡白", swatch: ["#121212", "#e7e7e4", "#ffffff"] },
  { id: "pastel", label: "粉彩", swatch: ["#a9d2f1", "#a7e1ca", "#f6b4a3"] },
  { id: "mono", label: "黑白", swatch: ["#121212", "#e2e2de", "#ffffff"] },
  { id: "ocean", label: "海洋", swatch: ["#9fcbef", "#9fdce0", "#173f5f"] },
  { id: "sage", label: "鼠尾草", swatch: ["#bfe0c4", "#ece2a8", "#2f6b4f"] },
];
interface Appearance { theme: Theme; palette: Palette; setTheme: (t: Theme) => void; setPalette: (p: Palette) => void }
const AppearanceCtx = createContext<Appearance>({ theme: "light", palette: "mist", setTheme: () => {}, setPalette: () => {} });

/** Inline script for <head>: applies the stored theme before first paint (no flash). */
export const APPEARANCE_SCRIPT = `try{var d=document.documentElement,t=JSON.parse(localStorage.getItem("finsight.theme")||'"light"'),p=JSON.parse(localStorage.getItem("finsight.palette.v3")||'"mist"');d.dataset.theme=t;d.dataset.palette=p}catch(e){}`;

export function AppearanceProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useStored<Theme>("finsight.theme", "light");
  const [palette, setPalette] = useStored<Palette>("finsight.palette.v3", "mist");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.palette = palette;
  }, [theme, palette]);
  const value = useMemo(() => ({ theme, palette, setTheme, setPalette }), [theme, palette, setTheme, setPalette]);
  return <AppearanceCtx.Provider value={value}>{children}</AppearanceCtx.Provider>;
}
export const useAppearance = () => useContext(AppearanceCtx);
