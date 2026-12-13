"use client";

// Research Lab (策略研究) client helpers: shared types, number formats and the background-job hook.
// All numbers are computed by the backend (/api/lab); the client only formats and draws them.

import { useEffect, useRef, useState } from "react";
import { api, del, post } from "./api";

export type Kind = "backtest" | "compare" | "conditions" | "weights" | "missing" | "industry";
export const KIND_LABEL: Record<Kind, string> = {
  backtest: "歷史策略驗證", compare: "多策略比較", conditions: "條件影響分析", weights: "權重敏感度分析", missing: "缺失資料處理實驗",
  industry: "產業研究",
};

export interface Stat { n: number; mean: number | null; median: number | null; std: number | null; min: number | null; max: number | null }
export interface LabMeta {
  real_data: boolean; source: string;
  strategies: { id: number; name: string; version: number; description: string }[];
  baselines: { key: string; name: string; kind?: "piotroski" | "metric_rank"; metric?: string; direction?: "desc" | "asc";
    signals?: { key: string; label: string; rule: string }[]; limitations: string[] }[];
  rank_metrics?: RankMetric[];
  industries: string[]; markets: string[]; annual_periods: string[]; price_range: [string, string] | null;
  earliest_selection_date: string | null; announce_rule: string; benchmark: { label: string; cached: boolean };
}
export interface ExperimentMeta {
  data_source: string; data_source_label: string; company_count: number; annual_range: string | null; latest_quarter: string | null;
  strategies: { key: string; id: number | null; name: string; version: number | null; definition: unknown }[];
  methods: string[]; limitations: string[];
}
export interface Experiment<R = unknown> {
  id: number; kind: Kind; name: string; created_at: string; duration_s: number | null; seed: number | null;
  params: Record<string, unknown>; meta: ExperimentMeta; summary: Record<string, unknown>; result: R; tables: string[];
}
export interface ExperimentRow {
  id: number; kind: Kind; kind_label: string; name: string; created_at: string; duration_s: number | null; seed: number | null;
  summary: Record<string, unknown>; strategies: string[];
}
export interface Job {
  id: string; kind: string; name: string; status: "running" | "done" | "error" | "cancelled"; message: string;
  done: number; total: number; error: string | null; experiment_id: number | null;
}

export interface RankMetric {
  key: string; name: string; unit: string; category: string; default_direction: "desc" | "asc" | "none"; higher_is_better: boolean | null;
}
export const isMetricKey = (k?: string | null) => !!k && k.startsWith("metric:");
/** A ranking key built from an indicator's default direction. "none" (no default direction) leaves the direction
 * empty so the researcher has to choose one; such a key is incomplete and cannot be run. */
export const metricKeyFor = (m: RankMetric) => `metric:${m.key}:${m.default_direction === "none" ? "" : m.default_direction}`;
export const incompleteMetricKey = (k?: string | null) => isMetricKey(k) && !/:(desc|asc)$/.test(k!);
/** Display name of a single-metric ranking baseline key (presets come from meta.baselines). */
export function metricKeyName(meta: LabMeta, key: string): string {
  const preset = meta.baselines.find((b) => b.key === key);
  if (preset) return preset.name;
  const [, m, d] = key.split(":");
  const def = meta.rank_metrics?.find((x) => x.key === m);
  return `${def?.name ?? m} 單一指標排名（${d === "asc" ? "由低至高" : "由高至低"}）`;
}

export interface StrategyRef { strategy_id?: number; baseline?: string; definition?: unknown; name?: string }

// ---------------------------------------------------------------- formats
export const pct = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(d)}%`;
export const pctPlain = (v: number | null | undefined, d = 1) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : `${v.toFixed(d)}%`;
export const ratio = (v: number | null | undefined, d = 1) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : `${(v * 100).toFixed(d)}%`;
export const num = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : v.toFixed(d);
export const pval = (p: number | null | undefined) =>
  p === null || p === undefined ? "—" : p < 0.001 ? "< 0.001" : p.toFixed(3);
export const money = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : `${Math.round(v).toLocaleString("zh-TW")} 元`;

/** Parse "0.1, 0.2 , 50" into numbers (blank / invalid parts are dropped). */
export const parseList = (s: string) => s.split(/[,，\s]+/).filter((x) => x !== "").map(Number).filter(Number.isFinite);

export const exportUrl = (id: number, format: "json" | "md" | "csv" | "panel" | "panel_columns", table?: string) =>
  `/api/lab/experiments/${id}/export?format=${format}${table ? `&table=${encodeURIComponent(table)}` : ""}`;

// ---------------------------------------------------------------- background jobs
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * Submit an experiment, poll its job until it leaves "running", return the stored experiment id.
 * State is only set from async callbacks (no setState in effects); polling stops on unmount.
 */
export function useLabJob() {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  const jobId = useRef<string | null>(null);
  const cancelAsked = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  async function start(kind: Kind, name: string, params: unknown): Promise<number | null> {
    setError(null);
    jobId.current = null;
    cancelAsked.current = false;
    setJob({ id: "", kind, name, status: "running", message: "送出中", done: 0, total: 0, error: null, experiment_id: null });
    let jid: string;
    try {
      jid = (await post<{ job_id: string }>("/api/lab/experiments", { kind, name, params })).job_id;
    } catch (e) {
      setJob(null);
      setError((e as Error).message);
      return null;
    }
    jobId.current = jid;
    if (cancelAsked.current) await del(`/api/lab/jobs/${jid}`).catch(() => undefined); // cancel pressed while submitting
    for (;;) {
      await sleep(600);
      if (!alive.current) return null;
      let j: Job;
      try { j = await api<Job>(`/api/lab/jobs/${jid}`); } catch (e) { setError((e as Error).message); setJob(null); return null; }
      if (!alive.current) return null;
      setJob(j);
      if (j.status === "done") return j.experiment_id;
      if (j.status !== "running") { if (j.error) setError(j.error); return null; }
    }
  }
  async function cancel() {
    cancelAsked.current = true;
    if (jobId.current) await del(`/api/lab/jobs/${jobId.current}`).catch(() => undefined);
  }
  return { job, error, running: job?.status === "running", start, cancel };
}
