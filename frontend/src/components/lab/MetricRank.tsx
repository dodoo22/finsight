"use client";

// 單一財務指標排名基準: shared display bits for backtest / comparison results.
import { CompanyLink } from "./common";

export interface MetricRankInfo {
  key: string; metric: string; metric_name: string; unit: string; direction: "desc" | "asc"; direction_label: string;
  formula: string; period: string | null; universe: number; ranked: number; negative: number; missing: number;
  missing_reasons: { reason: string; count: number }[];
  missing_companies?: { code: string; name: string; reason: string }[];
}

export function fmtMetric(v: number | null | undefined, unit: string): string {
  if (v === null || v === undefined) return "—";
  if (unit === "percent") return `${v.toFixed(2)}%`;
  if (unit === "times") return `${v.toFixed(2)} 倍`;
  if (unit === "twd_k") return `${(v / 1e5).toFixed(1)} 億`;
  if (unit === "twd") return `${v.toFixed(2)} 元`;
  return v.toLocaleString();
}

export function MetricRankNote({ m, asOf }: { m: MetricRankInfo; asOf?: string | null }) {
  return (
    <div className="rounded-lg bg-well px-4 py-2.5 text-[13px] text-ink-2">
      <div>
        單一指標排名：依 FY{m.period} 的 <b className="font-medium text-ink">{m.metric_name}</b> 原始數值{m.direction_label}排序（公式：{m.formula}）。
        母體 {m.universe.toLocaleString()} 家，參與排名 {m.ranked.toLocaleString()} 家（其中負值 {m.negative.toLocaleString()} 家，照原值排序、未歸零），
        無法計算而排除 {m.missing.toLocaleString()} 家。
      </div>
      {m.missing > 0 && (
        <div className="mt-1 text-[12px] text-ink-3">排除原因：{m.missing_reasons.slice(0, 5).map((r) => `${r.reason}（${r.count} 家）`).join("、")}</div>
      )}
      {!!m.missing_companies?.length && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-[12px] text-ink-3">排除的企業（列出前 {m.missing_companies.length} 家）</summary>
          <ul className="mt-1 max-h-64 space-y-0.5 overflow-auto text-[12px]">
            {m.missing_companies.map((x) => <li key={x.code}><CompanyLink code={x.code} name={x.name} asOf={asOf} />：{x.reason}</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}
