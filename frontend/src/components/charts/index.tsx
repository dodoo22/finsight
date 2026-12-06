"use client";

// Chart components (Recharts). Rules applied (dataviz skill): one y-axis per chart, fixed categorical
// order, 2px lines, ≥8px markers, recessive hairline grid, legend for ≥2 series, tooltip by default,
// text in ink tokens (never series colours). Missing values are gaps, never zeros.

import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar,
  RadarChart as RRadarChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { fmt, fmtNumberShort } from "@/lib/format";
import type { SeriesPoint } from "@/lib/types";

export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"];
const GRID = "#e7e7e7";
const AXIS = "#c2c2c2";
const INK2 = "#666666";
const TICK = { fill: INK2, fontSize: 11 };

export interface Series { key: string; label: string; data: SeriesPoint[] }

function merge(series: Series[]) {
  const periods: string[] = [];
  for (const s of series) for (const p of s.data) if (!periods.includes(p.period)) periods.push(p.period);
  return periods.map((period) => {
    const row: Record<string, string | number | null> = { period };
    for (const s of series) row[s.key] = s.data.find((p) => p.period === period)?.value ?? null;
    return row;
  });
}

function TooltipBox({ active, payload, label, unit }: { active?: boolean; payload?: { name: string; value: number | null; color: string }[]; label?: string; unit?: string | null }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-xs shadow-sm">
      <div className="mb-1 font-medium text-ink">{label}</div>
      {payload.map((p) => (
        <div key={p.name} className="flex items-center gap-2 text-ink-2">
          <span className="inline-block h-2 w-2 rounded-full" style={{ background: p.color }} />
          <span className="flex-1">{p.name}</span>
          <span className="tabular font-medium text-ink">{p.value === null || p.value === undefined ? "資料不足" : fmt(p.value, unit)}</span>
        </div>
      ))}
    </div>
  );
}

export function TrendChart({ series, unit, height = 220, zeroLine }: { series: Series[]; unit?: string | null; height?: number; zeroLine?: boolean }) {
  const data = merge(series);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="period" tick={TICK} tickLine={false} axisLine={{ stroke: AXIS }} />
        <YAxis tick={TICK} tickLine={false} axisLine={false} width={52} tickFormatter={(v) => fmtNumberShort(v, unit)} />
        {zeroLine && <ReferenceLine y={0} stroke={AXIS} />}
        <Tooltip content={<TooltipBox unit={unit} />} />
        {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: INK2 }} />}
        {series.map((s, i) => (
          <Line key={s.key} type="linear" dataKey={s.key} name={s.label} stroke={SERIES[i % SERIES.length]} strokeWidth={2}
            dot={{ r: 4, strokeWidth: 2, stroke: "#fff", fill: SERIES[i % SERIES.length] }} activeDot={{ r: 5 }} connectNulls={false} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function BarTrend({ data, unit, height = 220, label, colorIndex = 0 }: { data: SeriesPoint[]; unit?: string | null; height?: number; label: string; colorIndex?: number }) {
  const rows = data.map((p) => ({ period: p.period, [label]: p.value }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} barCategoryGap="30%">
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="period" tick={TICK} tickLine={false} axisLine={{ stroke: AXIS }} />
        <YAxis tick={TICK} tickLine={false} axisLine={false} width={52} tickFormatter={(v) => fmtNumberShort(v, unit)} />
        <ReferenceLine y={0} stroke={AXIS} />
        <Tooltip content={<TooltipBox unit={unit} />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
        <Bar dataKey={label} name={label} radius={[4, 4, 0, 0]} isAnimationActive={false}>
          {rows.map((r, i) => (
            <Cell key={i} fill={(r[label] as number) < 0 ? "#ec4647" : SERIES[colorIndex]} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Grouped bars of several same-unit metrics over periods (e.g. cash-flow components). */
export function GroupedBars({ series, unit, height = 240 }: { series: Series[]; unit?: string | null; height?: number }) {
  const data = merge(series);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} barGap={2}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="period" tick={TICK} tickLine={false} axisLine={{ stroke: AXIS }} />
        <YAxis tick={TICK} tickLine={false} axisLine={false} width={52} tickFormatter={(v) => fmtNumberShort(v, unit)} />
        <ReferenceLine y={0} stroke={AXIS} />
        <Tooltip content={<TooltipBox unit={unit} />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
        <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: INK2 }} />
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} fill={SERIES[i % SERIES.length]} radius={[3, 3, 0, 0]} isAnimationActive={false} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Radar of industry percentile ranks (0–100, higher = better after direction adjustment). Max 3 series. */
export function PercentileRadar({ axes, series, height = 260 }: {
  axes: { key: string; label: string }[];
  series: { key: string; label: string; values: Record<string, number | null> }[];
  height?: number;
}) {
  const shown = series.slice(0, 3);
  const data = axes.map((a) => {
    const row: Record<string, string | number | null> = { axis: a.label };
    for (const s of shown) row[s.key] = s.values[a.key];
    return row;
  });
  return (
    <ResponsiveContainer width="100%" height={height}>
      <RRadarChart data={data} outerRadius="72%">
        <PolarGrid stroke={GRID} />
        <PolarAngleAxis dataKey="axis" tick={{ fill: INK2, fontSize: 11 }} />
        <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
        <Tooltip content={({ active, payload, label }) => active && payload?.length ? (
          <div className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-xs shadow-sm">
            <div className="mb-1 font-medium">{label}</div>
            {payload.map((p) => (
              <div key={String(p.name)} className="flex gap-2 text-ink-2">
                <span className="flex-1">{p.name}</span>
                <span className="tabular text-ink">{p.value === null || p.value === undefined ? "資料不足" : `同業 PR ${Math.round(Number(p.value))}`}</span>
              </div>
            ))}
          </div>) : null} />
        {shown.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: INK2 }} />}
        {shown.map((s, i) => (
          <Radar key={s.key} dataKey={s.key} name={s.label} stroke={SERIES[i]} strokeWidth={2} fill={SERIES[i]} fillOpacity={0.12} isAnimationActive={false} />
        ))}
      </RRadarChart>
    </ResponsiveContainer>
  );
}

/** Simple horizontal proportion bar (HTML) — used for condition impact. */
export function MeterBar({ value, max, tone = "accent" }: { value: number; max: number; tone?: "accent" | "good" | "bad" | "warn" }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const color = { accent: "#257de0", good: "#0aac23", bad: "#dc3c3d", warn: "#fbb315" }[tone];
  return (
    <div className="h-1.5 w-full rounded-full bg-page">
      <div className="h-1.5 rounded-full" style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}
