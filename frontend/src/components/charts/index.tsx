"use client";

// Chart components (Recharts). Rules applied (dataviz skill): one y-axis per chart, fixed categorical
// order, 2px lines, ≥8px markers, recessive hairline grid, legend for ≥2 series, tooltip by default,
// text in ink tokens (never series colours). Missing values are gaps, never zeros.

import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar,
  RadarChart as RRadarChart, ReferenceArea, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { fmt, fmtNumberShort } from "@/lib/format";
import { useAppearance } from "@/lib/providers";
import type { SeriesPoint } from "@/lib/types";

// Validated dataviz palette — light steps on light surfaces, dark steps on dark (selected, not flipped).
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"];
const SERIES_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23"];
const LIGHT = { series: SERIES, grid: "#e2e6e9", axis: "#c2c2c2", ink2: "#5f6d78", dot: "#ffffff", negative: "#ec4647", cursor: "rgba(20,32,42,0.05)" };
const DARK = { series: SERIES_DARK, grid: "#303030", axis: "#474747", ink2: "#9c9c9c", dot: "#1a242b", negative: "#eb6263", cursor: "rgba(255,255,255,0.06)" };
const ANIM = { isAnimationActive: true, animationDuration: 700, animationEasing: "ease-out" as const };

export function useChartTheme() {
  const { theme } = useAppearance();
  const c = theme === "dark" ? DARK : LIGHT;
  return { ...c, tick: { fill: c.ink2, fontSize: 11 } };
}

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
    <div className="pop rounded-xl px-3 py-2 text-xs">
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
  const c = useChartTheme();
  const data = merge(series);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="period" tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={52} tickFormatter={(v) => fmtNumberShort(v, unit)} />
        {zeroLine && <ReferenceLine y={0} stroke={c.axis} />}
        <Tooltip content={<TooltipBox unit={unit} />} />
        {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: c.ink2 }} />}
        {series.map((s, i) => (
          <Line key={s.key} type="linear" dataKey={s.key} name={s.label} stroke={c.series[i % c.series.length]} strokeWidth={2}
            dot={{ r: 4, strokeWidth: 2, stroke: c.dot, fill: c.series[i % c.series.length] }} activeDot={{ r: 5 }} connectNulls={false} {...ANIM} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Daily close with the holding period shaded and the buy / sell fills marked (labelled, not colour-coded). */
export function PriceChart({ data, buy, sell, height = 260 }:
  { data: { date: string; close: number }[]; buy: { date: string; price: number }; sell: { date: string; price: number }; height?: number }) {
  const c = useChartTheme();
  const line = c.series[0];
  const mark = (label: string) => ({ value: label, position: "top" as const, fill: c.ink2, fontSize: 12, fontWeight: 600, offset: 10 });
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 22, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="date" tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} minTickGap={48}
          tickFormatter={(d: string) => d.slice(0, 7).replace("-", "/")} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={56} domain={["auto", "auto"]}
          tickFormatter={(v: number) => v.toLocaleString("zh-TW")} />
        <ReferenceArea x1={buy.date} x2={sell.date} fill={line} fillOpacity={0.06} ifOverflow="extendDomain" />
        <Tooltip cursor={{ stroke: c.axis }} content={({ active, payload, label }) => active && payload?.length ? (
          <div className="pop rounded-xl px-3 py-2 text-xs">
            <div className="mb-0.5 font-medium text-ink">{String(label)}</div>
            <div className="text-ink-2">收盤價 <span className="tabular font-semibold text-ink">{Number(payload[0].value).toLocaleString("zh-TW")}</span> 元</div>
          </div>
        ) : null} />
        <Line type="linear" dataKey="close" name="收盤價" stroke={line} strokeWidth={2} dot={false} activeDot={{ r: 4 }} {...ANIM} />
        <ReferenceDot x={buy.date} y={buy.price} r={5} fill={c.dot} stroke={line} strokeWidth={2} label={mark("買進")} />
        <ReferenceDot x={sell.date} y={sell.price} r={5} fill={line} stroke={c.dot} strokeWidth={2} label={mark("賣出")} />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function BarTrend({ data, unit, height = 220, label, colorIndex = 0 }: { data: SeriesPoint[]; unit?: string | null; height?: number; label: string; colorIndex?: number }) {
  const c = useChartTheme();
  const rows = data.map((p) => ({ period: p.period, [label]: p.value }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} barCategoryGap="30%">
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="period" tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={52} tickFormatter={(v) => fmtNumberShort(v, unit)} />
        <ReferenceLine y={0} stroke={c.axis} />
        <Tooltip content={<TooltipBox unit={unit} />} cursor={{ fill: c.cursor }} />
        <Bar dataKey={label} name={label} radius={[4, 4, 0, 0]} {...ANIM}>
          {rows.map((r, i) => (
            <Cell key={i} fill={(r[label] as number) < 0 ? c.negative : c.series[colorIndex]} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Grouped bars of several same-unit metrics over periods (e.g. cash-flow components). */
export function GroupedBars({ series, unit, height = 240 }: { series: Series[]; unit?: string | null; height?: number }) {
  const c = useChartTheme();
  const data = merge(series);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} barGap={2}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="period" tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={52} tickFormatter={(v) => fmtNumberShort(v, unit)} />
        <ReferenceLine y={0} stroke={c.axis} />
        <Tooltip content={<TooltipBox unit={unit} />} cursor={{ fill: c.cursor }} />
        <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: c.ink2 }} />
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} fill={c.series[i % c.series.length]} radius={[3, 3, 0, 0]} {...ANIM} />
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
  const c = useChartTheme();
  const shown = series.slice(0, 3);
  const data = axes.map((a) => {
    const row: Record<string, string | number | null> = { axis: a.label };
    for (const s of shown) row[s.key] = s.values[a.key];
    return row;
  });
  return (
    <ResponsiveContainer width="100%" height={height}>
      <RRadarChart data={data} outerRadius="72%">
        <PolarGrid stroke={c.grid} />
        <PolarAngleAxis dataKey="axis" tick={{ fill: c.ink2, fontSize: 11 }} />
        <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
        <Tooltip content={({ active, payload, label }) => active && payload?.length ? (
          <div className="pop rounded-xl px-3 py-2 text-xs">
            <div className="mb-1 font-medium">{label}</div>
            {payload.map((p) => (
              <div key={String(p.name)} className="flex gap-2 text-ink-2">
                <span className="flex-1">{p.name}</span>
                <span className="tabular text-ink">{p.value === null || p.value === undefined ? "資料不足" : `同業 PR ${Math.round(Number(p.value))}`}</span>
              </div>
            ))}
          </div>) : null} />
        {shown.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: c.ink2 }} />}
        {shown.map((s, i) => (
          <Radar key={s.key} dataKey={s.key} name={s.label} stroke={c.series[i]} strokeWidth={2} fill={c.series[i]} fillOpacity={0.12} {...ANIM} />
        ))}
      </RRadarChart>
    </ResponsiveContainer>
  );
}

/** Simple horizontal proportion bar (HTML) — used for condition impact. */
export function MeterBar({ value, max, tone = "accent" }: { value: number; max: number; tone?: "accent" | "good" | "bad" | "warn" }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const color = { accent: undefined, good: "var(--color-good)", bad: "var(--color-bad)", warn: "var(--color-warn)" }[tone];
  return (
    <div className="h-1 w-full overflow-hidden rounded-full bg-well">
      <div className="meter-fill h-1 rounded-full transition-[width] duration-700 ease-out" style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}
