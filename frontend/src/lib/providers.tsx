"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import { useStored } from "./hooks";
import type { DatasetSummary, MetricDef } from "./types";

interface Meta {
  metrics: MetricDef[];
  byKey: Record<string, MetricDef>;
  dataset: (DatasetSummary & { ai: { enabled: boolean; model: string | null; mode: string }; sync_logs: unknown[] }) | null;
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
