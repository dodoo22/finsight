"use client";

// Chart components (Recharts). Rules applied (dataviz skill): one y-axis per chart, fixed categorical
// order, 2px lines, ≥8px markers, recessive hairline grid, legend for ≥2 series, tooltip by default,
// text in ink tokens (never series colours). Missing values are gaps, never zeros.

import { useId } from "react";
import {
  Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, LabelList, Legend, Line, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar,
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
    <div className="pop rounded-xl px-3 py-2.5 text-xs">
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

// ---------------------------------------------------------------- shared design language
// Palette picked by the user (2026-12-08, 「高級感配色」): #567FB8 blue → #798DB7 periwinkle, #E0E8EA mist for grid and hover.
// These hues sit too close together to tell series apart (validator: ΔE < 8), so they are used only where one colour
// carries no identity (single-series charts). Multi-series charts keep the validated SERIES order.
const SAPPHIRE = {
  light: { deep: "#567fb8", soft: "#798db7", muted: "#cad4e3", grid: "#e0e8ea", cursor: "rgba(224,232,234,0.7)", chip: "#263241", chipInk: "#ffffff" },
  dark: { deep: "#7d9fd0", soft: "#8f9fba", muted: "#3a4658", grid: "#2c3540", cursor: "rgba(143,159,186,0.12)", chip: "#e3e9ee", chipInk: "#18212b" },
};
export function useSapphire() {
  const { theme } = useAppearance();
  return theme === "dark" ? SAPPHIRE.dark : SAPPHIRE.light;
}

/** Bar gradients: the single-series sapphire (deep → soft), or each series colour fading slightly toward the baseline. */
export function BarFills({ id, colors, horizontal, solo }: { id: string; colors: string[]; horizontal?: boolean; solo?: { deep: string; soft: string } }) {
  const dir = { x1: "0", y1: "0", x2: horizontal ? "1" : "0", y2: horizontal ? "0" : "1" };
  return (
    <defs>
      {solo ? (
        <linearGradient id={`${id}-0`} {...dir}>
          <stop offset="0" stopColor={horizontal ? solo.soft : solo.deep} />
          <stop offset="1" stopColor={horizontal ? solo.deep : solo.soft} />
        </linearGradient>
      ) : colors.map((col, i) => (
        <linearGradient key={i} id={`${id}-${i}`} {...dir}>
          <stop offset="0" stopColor={col} stopOpacity={horizontal ? 0.75 : 1} />
          <stop offset="1" stopColor={col} stopOpacity={horizontal ? 1 : 0.78} />
        </linearGradient>
      ))}
    </defs>
  );
}

/** Index of the largest value (the bar a single-series chart puts in focus). */
export const argmax = (vals: (number | null | undefined)[]) =>
  vals.reduce<number>((best, v, i) => ((v ?? -Infinity) > (vals[best] ?? -Infinity) ? i : best), 0);
/** Index of the last non-null value (the latest period). */
export const lastIndex = (vals: (number | null | undefined)[]) => vals.map((v) => v !== null && v !== undefined).lastIndexOf(true);

export type LabelProps = { x?: number | string; y?: number | string; width?: number | string; height?: number | string; value?: unknown; index?: number };
/** Value label: a dark chip on the focused mark, a small quiet number on the others (or nothing, with onlyFocus). */
export function focusLabel(p: LabelProps, hi: number, format: (v: number) => string, theme: { chip: string; chipInk: string; ink: string },
  opts: { horizontal?: boolean; onlyFocus?: boolean; anchorEnd?: boolean } = {}) {
  if (p.value === null || p.value === undefined) return null;
  const x = Number(p.x), y = Number(p.y), w = Number(p.width ?? 0), h = Number(p.height ?? 0);
  const text = format(Number(p.value));
  const below = !opts.horizontal && h < 0; // negative column: label goes under it
  if (p.index !== hi) {
    if (opts.onlyFocus) return null;
    return opts.horizontal
      ? <text x={x + w + 8} y={y + h / 2 + 4} fontSize={11} fill={theme.ink}>{text}</text>
      : <text x={x + w / 2} y={below ? y + 14 : y - 7} textAnchor="middle" fontSize={11} fill={theme.ink}>{text}</text>;
  }
  const cw = [...text].reduce((n, ch) => n + (ch.charCodeAt(0) > 255 ? 11 : 6.8), 0) + 18;
  // anchorEnd: the chip ends at the point (used for the last point of a line, which sits at the right edge)
  const cx = opts.horizontal ? x + w + 8 : opts.anchorEnd ? x - cw + 10 : x + w / 2 - cw / 2;
  const cy = opts.horizontal ? y + h / 2 - 10 : below ? y + 6 : y - 28;
  return (
    <g>
      <rect x={cx} y={cy} width={cw} height={20} rx={10} fill={theme.chip} />
      <text x={cx + cw / 2} y={cy + 14} textAnchor="middle" fontSize={11} fontWeight={600} fill={theme.chipInk}>{text}</text>
    </g>
  );
}

/** Takeaway above a single-series chart: the latest value, its period, and the change from the previous period
 *  (percentage points for percent metrics). Neutral ink: a rise is not automatically good. */
export function Headline({ data, unit }: { data: SeriesPoint[]; unit?: string | null }) {
  const pts = data.filter((p) => p.value !== null && p.value !== undefined) as { period: string; value: number }[];
  const last = pts[pts.length - 1], prev = pts[pts.length - 2];
  if (!last) return null;
  let change: string | null = null;
  if (prev) {
    if (unit === "percent") change = `${last.value - prev.value >= 0 ? "+" : "−"}${Math.abs(last.value - prev.value).toFixed(1)} 個百分點`;
    else if (prev.value > 0) { const r = ((last.value - prev.value) / prev.value) * 100; change = `${r >= 0 ? "+" : "−"}${Math.abs(r).toFixed(1)}%`; }
  }
  return (
    <div className="mb-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 px-1">
      <span className="tabular text-[28px] font-light leading-none tracking-[-0.01em] text-ink">{fmt(last.value, unit)}</span>
      <span className="text-[12px] text-ink-3">{last.period}</span>
      {change && <span className="tabular rounded-full bg-well px-2 py-0.5 text-[11.5px] text-ink-2">較 {prev.period} {change}</span>}
    </div>
  );
}

const shortTick = (unit?: string | null) => (v: number) => fmtNumberShort(v, unit);

// ---------------------------------------------------------------- charts
export function TrendChart({ series, unit, height = 220, zeroLine, headline }:
  { series: Series[]; unit?: string | null; height?: number; zeroLine?: boolean; headline?: boolean }) {
  const c = useChartTheme();
  const s1 = useSapphire();
  const data = merge(series);
  const wash = `wash-${useId().replace(/:/g, "")}`;
  const single = series.length === 1;
  const last = single ? lastIndex(data.map((r) => r[series[0].key] as number | null)) : -1;
  const grid = single ? s1.grid : c.grid;
  return (
    <div>
      {single && headline !== false && <Headline data={series[0].data} unit={unit} />}
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={data} margin={{ top: single ? 30 : 8, right: single ? 24 : 12, bottom: 0, left: 0 }}>
          {single && (
            <defs>
              <linearGradient id={wash} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor={s1.deep} stopOpacity={0.16} /><stop offset="1" stopColor={s1.deep} stopOpacity={0} />
              </linearGradient>
            </defs>
          )}
          <CartesianGrid stroke={grid} strokeDasharray="3 4" vertical={false} />
          <XAxis dataKey="period" tick={c.tick} tickLine={false} axisLine={false} tickMargin={8} />
          <YAxis tick={c.tick} tickLine={false} axisLine={false} width={64} tickFormatter={shortTick(unit)} />
          {zeroLine && <ReferenceLine y={0} stroke={c.axis} />}
          <Tooltip cursor={{ stroke: single ? s1.muted : c.axis, strokeDasharray: "4 4" }} content={<TooltipBox unit={unit} />} />
          {!single && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, paddingTop: 6 }} formatter={(v) => <span style={{ color: c.ink2 }}>{v}</span>} />}
          {single && <Area type="monotone" dataKey={series[0].key} fill={`url(#${wash})`} stroke="none" baseValue="dataMin" connectNulls={false}
            legendType="none" tooltipType="none" {...ANIM} />}
          {series.map((s, i) => {
            const color = single ? s1.deep : c.series[i % c.series.length];
            return (
              <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={color} strokeWidth={2.25}
                dot={{ r: 4, strokeWidth: 2, stroke: color, fill: c.dot }} activeDot={{ r: 5, strokeWidth: 2, stroke: c.dot, fill: color }}
                connectNulls={false} {...ANIM}>
                {single && <LabelList dataKey={s.key} content={(p) => focusLabel(p as LabelProps, last, (v) => fmt(v, unit), { ...s1, ink: c.ink2 }, { onlyFocus: true, anchorEnd: true })} />}
              </Line>
            );
          })}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Daily close with the holding period shaded and the buy / sell fills marked (labelled, not colour-coded). */
export function PriceChart({ data, buy, sell, height = 260 }:
  { data: { date: string; close: number }[]; buy: { date: string; price: number }; sell: { date: string; price: number }; height?: number }) {
  const c = useChartTheme();
  const s1 = useSapphire();
  const line = s1.deep;
  const wash = `wash-${useId().replace(/:/g, "")}`;
  const mark = (label: string) => ({ value: label, position: "top" as const, fill: c.ink2, fontSize: 12, fontWeight: 600, offset: 10 });
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ top: 22, right: 16, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id={wash} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={line} stopOpacity={0.16} /><stop offset="1" stopColor={line} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke={s1.grid} strokeDasharray="3 4" vertical={false} />
        <XAxis dataKey="date" tick={c.tick} tickLine={false} axisLine={false} tickMargin={8} minTickGap={48}
          tickFormatter={(d: string) => d.slice(0, 7).replace("-", "/")} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={56} domain={["auto", "auto"]}
          tickFormatter={(v: number) => v.toLocaleString("zh-TW")} />
        <ReferenceArea x1={buy.date} x2={sell.date} fill={line} fillOpacity={0.07} ifOverflow="extendDomain" />
        <Tooltip cursor={{ stroke: s1.muted, strokeDasharray: "4 4" }} content={({ active, payload, label }) => active && payload?.length ? (
          <div className="pop rounded-xl px-3 py-2.5 text-xs">
            <div className="mb-0.5 font-medium text-ink">{String(label)}</div>
            <div className="text-ink-2">收盤價 <span className="tabular font-semibold text-ink">{Number(payload[0].value).toLocaleString("zh-TW")}</span> 元</div>
          </div>
        ) : null} />
        <Area type="monotone" dataKey="close" fill={`url(#${wash})`} stroke="none" baseValue="dataMin" legendType="none" tooltipType="none" {...ANIM} />
        <Line type="monotone" dataKey="close" name="收盤價" stroke={line} strokeWidth={2.25} dot={false}
          activeDot={{ r: 5, strokeWidth: 2, stroke: c.dot, fill: line }} {...ANIM} />
        <ReferenceDot x={buy.date} y={buy.price} r={5} fill={c.dot} stroke={line} strokeWidth={2} label={mark("買進")} />
        <ReferenceDot x={sell.date} y={sell.price} r={5} fill={line} stroke={c.dot} strokeWidth={2} label={mark("賣出")} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

/** One metric over periods: rounded columns, the latest period in focus (sapphire + value chip), earlier ones quiet.
 *  Negative values keep the negative colour so a loss never reads as a small gain. */
export function BarTrend({ data, unit, height = 220, label, headline }:
  { data: SeriesPoint[]; unit?: string | null; height?: number; label: string; colorIndex?: number; headline?: boolean }) {
  const c = useChartTheme();
  const s1 = useSapphire();
  const fill = `bt-${useId().replace(/:/g, "")}`;
  const rows = data.map((p) => ({ period: p.period, [label]: p.value }));
  const hi = lastIndex(data.map((p) => p.value));
  const hasNeg = data.some((p) => (p.value ?? 0) < 0);
  return (
    <div>
      {headline !== false && <Headline data={data} unit={unit} />}
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={rows} margin={{ top: 30, right: 12, bottom: hasNeg ? 22 : 0, left: 0 }} barCategoryGap="30%">
          <BarFills id={fill} colors={[s1.deep]} solo={s1} />
          <CartesianGrid stroke={s1.grid} strokeDasharray="3 4" vertical={false} />
          <XAxis dataKey="period" tick={c.tick} tickLine={false} axisLine={false} tickMargin={8} />
          <YAxis tick={c.tick} tickLine={false} axisLine={false} width={64} tickFormatter={shortTick(unit)} />
          <ReferenceLine y={0} stroke={c.axis} />
          <Tooltip content={<TooltipBox unit={unit} />} cursor={{ fill: s1.cursor, stroke: "none" }} />
          <Bar dataKey={label} name={label} fill={s1.deep} radius={[10, 10, 4, 4]} maxBarSize={36} {...ANIM}>
            {rows.map((r, i) => {
              const v = r[label] as number | null;
              const neg = (v ?? 0) < 0;
              return <Cell key={i} fill={neg ? c.negative : i === hi ? `url(#${fill}-0)` : s1.muted} fillOpacity={neg && i !== hi ? 0.55 : 1} />;
            })}
            <LabelList dataKey={label} content={(p) => focusLabel(p as LabelProps, hi, (v) => fmtNumberShort(v, unit), { ...s1, ink: c.ink2 }, { onlyFocus: true })} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Grouped bars of several same-unit metrics over periods (e.g. cash-flow components). */
export function GroupedBars({ series, unit, height = 240 }: { series: Series[]; unit?: string | null; height?: number }) {
  const c = useChartTheme();
  const data = merge(series);
  const fill = `gb-${useId().replace(/:/g, "")}`;
  const colors = series.map((_, i) => c.series[i % c.series.length]);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} barGap={3} barCategoryGap="24%">
        <BarFills id={fill} colors={colors} />
        <CartesianGrid stroke={c.grid} strokeDasharray="3 4" vertical={false} />
        <XAxis dataKey="period" tick={c.tick} tickLine={false} axisLine={false} tickMargin={8} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={64} tickFormatter={shortTick(unit)} />
        <ReferenceLine y={0} stroke={c.axis} />
        <Tooltip content={<TooltipBox unit={unit} />} cursor={{ fill: c.cursor, stroke: "none" }} />
        <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, paddingTop: 6 }} formatter={(v) => <span style={{ color: c.ink2 }}>{v}</span>} />
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} fill={colors[i]} radius={5} maxBarSize={14} {...ANIM}>
            {data.map((_, j) => <Cell key={j} fill={`url(#${fill}-${i})`} />)}
          </Bar>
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
  const s1 = useSapphire();
  const shown = series.slice(0, 3);
  const colors = shown.length === 1 ? [s1.deep] : shown.map((_, i) => c.series[i]);
  const data = axes.map((a) => {
    const row: Record<string, string | number | null> = { axis: a.label };
    for (const s of shown) row[s.key] = s.values[a.key];
    return row;
  });
  return (
    <ResponsiveContainer width="100%" height={height}>
      <RRadarChart data={data} outerRadius="72%">
        <PolarGrid stroke={shown.length === 1 ? s1.grid : c.grid} strokeDasharray="3 4" />
        <PolarAngleAxis dataKey="axis" tick={{ fill: c.ink2, fontSize: 11 }} />
        <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
        <Tooltip content={({ active, payload, label }) => active && payload?.length ? (
          <div className="pop rounded-xl px-3 py-2.5 text-xs">
            <div className="mb-1 font-medium">{label}</div>
            {payload.map((p) => (
              <div key={String(p.name)} className="flex gap-2 text-ink-2">
                <span className="flex-1">{p.name}</span>
                <span className="tabular text-ink">{p.value === null || p.value === undefined ? "資料不足" : `同業 PR ${Math.round(Number(p.value))}`}</span>
              </div>
            ))}
          </div>) : null} />
        {shown.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11 }} formatter={(v) => <span style={{ color: c.ink2 }}>{v}</span>} />}
        {shown.map((s, i) => (
          <Radar key={s.key} dataKey={s.key} name={s.label} stroke={colors[i]} strokeWidth={2} fill={colors[i]} fillOpacity={shown.length === 1 ? 0.18 : 0.12}
            dot={{ r: 3, fill: c.dot, stroke: colors[i], strokeWidth: 2 }} {...ANIM} />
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
