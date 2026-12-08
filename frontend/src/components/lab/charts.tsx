"use client";

// Research Lab charts. Same rules as components/charts: fixed series order, one y-axis, 2px lines,
// hairline grid, legend for ≥2 series, tooltip on every mark, missing values are gaps (never 0).

import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart,
  Tooltip, XAxis, YAxis, ZAxis,
} from "recharts";
import { useChartTheme } from "@/components/charts";
import type { LegendItem } from "./common";

export function useSeriesLegend(labels: string[]): LegendItem[] {
  const c = useChartTheme();
  return labels.map((label, i) => ({ label, color: c.series[i % c.series.length] }));
}

function Box({ title, lines }: { title: string; lines: { label: string; value: string; color?: string }[] }) {
  return (
    <div className="pop rounded-xl px-3 py-2 text-xs">
      <div className="mb-1 font-medium text-ink">{title}</div>
      {lines.map((l) => (
        <div key={l.label} className="flex items-center gap-2 text-ink-2">
          {l.color && <span className="inline-block h-2 w-2 rounded-full" style={{ background: l.color }} />}
          <span className="flex-1">{l.label}</span>
          <span className="tabular font-medium text-ink">{l.value}</span>
        </div>
      ))}
    </div>
  );
}

/** Several lines over a shared x (dates or numeric settings). Values null = gap. */
export function Lines({ rows, x, series, yFmt, xFmt = (v) => String(v), height = 280, zero, reversed, dots }:
  { rows: Record<string, string | number | null>[]; x: string; series: { key: string; label: string }[];
    yFmt: (v: number) => string; xFmt?: (v: string | number) => string; height?: number; zero?: boolean; reversed?: boolean; dots?: boolean }) {
  const c = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 4 }}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey={x} tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} minTickGap={40} tickFormatter={xFmt} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={60} tickFormatter={yFmt} reversed={reversed}
          domain={["auto", "auto"]} allowDecimals={!reversed} />
        {zero && <ReferenceLine y={0} stroke={c.axis} />}
        <Tooltip cursor={{ stroke: c.axis }} content={({ active, payload, label }) => active && payload?.length ? (
          <Box title={xFmt(label as string)} lines={payload.map((p) => ({
            label: String(p.name), color: String(p.color), value: p.value === null || p.value === undefined ? "無資料" : yFmt(Number(p.value)),
          }))} />
        ) : null} />
        {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: c.ink2 }} />}
        {series.map((s, i) => (
          <Line key={s.key} type="linear" dataKey={s.key} name={s.label} stroke={c.series[i % c.series.length]} strokeWidth={2}
            dot={dots ? { r: 4, strokeWidth: 2, stroke: c.dot, fill: c.series[i % c.series.length] } : false}
            activeDot={{ r: 4 }} connectNulls={false} isAnimationActive={rows.length < 400} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Vertical bars of one or more series over categories. */
export function Bars({ rows, x, series, yFmt, height = 260, horizontal }:
  { rows: Record<string, string | number | null>[]; x: string; series: { key: string; label: string }[];
    yFmt: (v: number) => string; height?: number; horizontal?: boolean }) {
  const c = useChartTheme();
  const tooltip = (
    <Tooltip cursor={{ fill: c.cursor }} content={({ active, payload, label }) => active && payload?.length ? (
      <Box title={String(label)} lines={payload.map((p) => ({
        label: String(p.name), color: String(p.color), value: p.value === null || p.value === undefined ? "無資料" : yFmt(Number(p.value)),
      }))} />
    ) : null} />
  );
  return (
    <ResponsiveContainer width="100%" height={height}>
      {horizontal ? (
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 8 }} barGap={2}>
          <CartesianGrid stroke={c.grid} horizontal={false} />
          <XAxis type="number" tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} tickFormatter={yFmt} />
          <YAxis type="category" dataKey={x} tick={c.tick} tickLine={false} axisLine={false} width={190} interval={0}
            tickFormatter={(v: string) => (v.length > 16 ? `${v.slice(0, 15)}…` : v)} />
          {tooltip}
          {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: c.ink2 }} />}
          {series.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.label} fill={c.series[i % c.series.length]} radius={[0, 3, 3, 0]} />)}
        </BarChart>
      ) : (
        <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 4 }} barGap={2}>
          <CartesianGrid stroke={c.grid} vertical={false} />
          <XAxis dataKey={x} tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} interval={0} />
          <YAxis tick={c.tick} tickLine={false} axisLine={false} width={60} tickFormatter={yFmt} />
          <ReferenceLine y={0} stroke={c.axis} />
          {tooltip}
          {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, color: c.ink2 }} />}
          {series.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.label} fill={c.series[i % c.series.length]} radius={[3, 3, 0, 0]} />)}
        </BarChart>
      )}
    </ResponsiveContainer>
  );
}

/** Histogram-like bars where each bar carries its own label (single series). */
export function SimpleBars({ rows, yFmt, height = 220, colorIndex = 0, label }:
  { rows: { name: string; value: number | null; n?: number }[]; yFmt: (v: number) => string; height?: number; colorIndex?: number; label: string }) {
  const c = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 4 }}>
        <CartesianGrid stroke={c.grid} vertical={false} />
        <XAxis dataKey="name" tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} interval={0} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={60} tickFormatter={yFmt} />
        <ReferenceLine y={0} stroke={c.axis} />
        <Tooltip cursor={{ fill: c.cursor }} content={({ active, payload, label: l }) => active && payload?.length ? (
          <Box title={String(l)} lines={[{ label, value: payload[0].value === null ? "無資料" : yFmt(Number(payload[0].value)) },
            ...(payload[0].payload.n !== undefined ? [{ label: "企業數", value: String(payload[0].payload.n) }] : [])]} />
        ) : null} />
        <Bar dataKey="value" name={label} radius={[3, 3, 0, 0]}>
          {rows.map((_, i) => <Cell key={i} fill={c.series[colorIndex]} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Score (x) vs outcome (y), one dot per company; click a dot to open its statements. */
export function ScoreScatter({ points, xLabel, yLabel, yFmt, onPick, height = 320 }:
  { points: { code: string; name: string; x: number; y: number }[]; xLabel: string; yLabel: string;
    yFmt: (v: number) => string; onPick?: (code: string) => void; height?: number }) {
  const c = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ScatterChart margin={{ top: 8, right: 16, bottom: 16, left: 4 }}>
        <CartesianGrid stroke={c.grid} />
        <XAxis type="number" dataKey="x" name={xLabel} tick={c.tick} tickLine={false} axisLine={{ stroke: c.axis }} domain={[0, 100]}
          label={{ value: xLabel, position: "insideBottom", offset: -8, fill: c.ink2, fontSize: 11 }} />
        <YAxis type="number" dataKey="y" name={yLabel} tick={c.tick} tickLine={false} axisLine={false} width={60} tickFormatter={yFmt} />
        <ZAxis range={[36, 36]} />
        <ReferenceLine y={0} stroke={c.axis} />
        <Tooltip cursor={{ stroke: c.axis }} content={({ active, payload }) => active && payload?.length ? (
          <Box title={`${payload[0].payload.code} ${payload[0].payload.name}`} lines={[
            { label: xLabel, value: Number(payload[0].payload.x).toFixed(1) },
            { label: yLabel, value: yFmt(Number(payload[0].payload.y)) },
          ]} />
        ) : null} />
        <Scatter data={points} fill={c.series[0]} fillOpacity={0.55} stroke={c.dot} strokeWidth={1}
          onClick={(p: { payload?: { code: string } }) => p.payload && onPick?.(p.payload.code)} isAnimationActive={false}
          style={{ cursor: onPick ? "pointer" : undefined }} />
      </ScatterChart>
    </ResponsiveContainer>
  );
}

/** Similarity matrix (0–1) as an SVG heatmap: one hue, light → dark; every cell is labelled. */
export function Heatmap({ labels, matrix, height }: { labels: string[]; matrix: (number | null)[][]; height?: number }) {
  const c = useChartTheme();
  const n = labels.length;
  const left = 170, top = 10, cell = Math.max(44, Math.min(80, 520 / Math.max(1, n)));
  const w = left + n * cell + 10, h = height ?? top + n * cell + 90;
  return (
    <svg data-chart viewBox={`0 0 ${w} ${h}`} width="100%" style={{ maxWidth: w }} role="img" aria-label="策略重疊熱度圖">
      {matrix.map((row, i) => row.map((v, j) => {
        const t = v ?? 0;
        return (
          <g key={`${i}-${j}`}>
            <rect x={left + j * cell + 1} y={top + i * cell + 1} width={cell - 2} height={cell - 2} rx={4}
              fill={v === null ? c.grid : c.series[0]} fillOpacity={v === null ? 0.5 : 0.1 + 0.85 * t}>
              <title>{`${labels[i]} × ${labels[j]}：${v === null ? "無法計算（入選為 0）" : v.toFixed(3)}`}</title>
            </rect>
            <text x={left + j * cell + cell / 2} y={top + i * cell + cell / 2 + 4} textAnchor="middle" fontSize={11.5}
              fill={v !== null && t > 0.55 ? "#ffffff" : c.ink2}>{v === null ? "—" : v.toFixed(2)}</text>
          </g>
        );
      }))}
      {labels.map((l, i) => (
        <text key={`r${i}`} x={left - 8} y={top + i * cell + cell / 2 + 4} textAnchor="end" fontSize={11.5} fill={c.ink2}>{l.length > 14 ? `${l.slice(0, 13)}…` : l}</text>
      ))}
      {labels.map((l, j) => (
        <text key={`c${j}`} x={left + j * cell + cell / 2} y={top + n * cell + 14} textAnchor="end" fontSize={11.5} fill={c.ink2}
          transform={`rotate(-35 ${left + j * cell + cell / 2} ${top + n * cell + 14})`}>{l.length > 10 ? `${l.slice(0, 9)}…` : l}</text>
      ))}
    </svg>
  );
}
