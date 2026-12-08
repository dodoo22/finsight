"use client";

// Research Lab charts. Same rules as components/charts: fixed series order, one y-axis, 2px lines,
// hairline grid, legend for ≥2 series, tooltip on every mark, missing values are gaps (never 0).

import {
  Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, LabelList, Legend, Line, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart,
  Tooltip, XAxis, YAxis, ZAxis,
} from "recharts";
import { useId } from "react";
import { argmax, BarFills, focusLabel, type LabelProps, useChartTheme, useSapphire } from "@/components/charts";
import type { LegendItem } from "./common";

export function useSeriesLegend(labels: string[]): LegendItem[] {
  const c = useChartTheme();
  return labels.map((label, i) => ({ label, color: c.series[i % c.series.length] }));
}

function Box({ title, lines }: { title: string; lines: { label: string; value: string; color?: string }[] }) {
  return (
    <div className="pop min-w-36 rounded-xl px-3 py-2.5 text-xs">
      <div className="mb-1.5 font-medium text-ink">{title}</div>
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

/** Several lines over a shared x (dates or numeric settings). Values null = gap. One line is drawn in sapphire with a soft wash. */
export function Lines({ rows, x, series, yFmt, xFmt = (v) => String(v), height = 280, zero, reversed, dots }:
  { rows: Record<string, string | number | null>[]; x: string; series: { key: string; label: string }[];
    yFmt: (v: number) => string; xFmt?: (v: string | number) => string; height?: number; zero?: boolean; reversed?: boolean; dots?: boolean }) {
  const c = useChartTheme();
  const s1 = useSapphire();
  const wash = `wash-${useId().replace(/:/g, "")}`;
  const single = series.length === 1;
  const colors = single ? [s1.deep] : series.map((_, i) => c.series[i % c.series.length]);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 4 }}>
        {single && (
          <defs>
            <linearGradient id={wash} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor={s1.deep} stopOpacity={0.16} /><stop offset="1" stopColor={s1.deep} stopOpacity={0} />
            </linearGradient>
          </defs>
        )}
        <CartesianGrid stroke={single ? s1.grid : c.grid} strokeDasharray="3 4" vertical={false} />
        <XAxis dataKey={x} tick={c.tick} tickLine={false} axisLine={false} tickMargin={8} minTickGap={40} tickFormatter={xFmt} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={60} tickFormatter={yFmt} reversed={reversed}
          domain={["auto", "auto"]} allowDecimals={!reversed} />
        {zero && <ReferenceLine y={0} stroke={c.axis} />}
        <Tooltip cursor={{ stroke: single ? s1.muted : c.axis, strokeDasharray: "4 4" }} content={({ active, payload, label }) => active && payload?.length ? (
          <Box title={xFmt(label as string)} lines={payload.map((p) => ({
            label: String(p.name), color: String(p.color), value: p.value === null || p.value === undefined ? "無資料" : yFmt(Number(p.value)),
          }))} />
        ) : null} />
        {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, paddingTop: 6 }} formatter={(v) => <span style={{ color: c.ink2 }}>{v}</span>} />}
        {single && !reversed && <Area type="monotone" dataKey={series[0].key} fill={`url(#${wash})`} stroke="none" baseValue="dataMin"
          connectNulls={false} legendType="none" tooltipType="none" isAnimationActive={rows.length < 400} />}
        {series.map((s, i) => (
          <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={colors[i]} strokeWidth={2.25}
            dot={dots ? { r: 4, strokeWidth: 2, stroke: colors[i], fill: c.dot } : false}
            activeDot={{ r: 5, strokeWidth: 2, stroke: c.dot, fill: colors[i] }} connectNulls={false} isAnimationActive={rows.length < 400} />
        ))}
      </ComposedChart>
    </ResponsiveContainer>
  );
}

/** Bars of one or more series over categories (vertical by default). Single-series bars carry their value at the bar end. */
export function Bars({ rows, x, series, yFmt, height = 260, horizontal }:
  { rows: Record<string, string | number | null>[]; x: string; series: { key: string; label: string }[];
    yFmt: (v: number) => string; height?: number; horizontal?: boolean }) {
  const c = useChartTheme();
  const fill = `bars-${useId().replace(/:/g, "")}`;
  const single = series.length === 1;
  const sapphire = useSapphire();
  const grid = single ? sapphire.grid : c.grid, cursor = single ? sapphire.cursor : c.cursor;
  const colors = single ? [sapphire.deep] : series.map((_, i) => c.series[i % c.series.length]);
  const max = Math.max(0, ...rows.flatMap((r) => series.map((s) => Number(r[s.key] ?? 0))));
  const tooltip = (
    <Tooltip cursor={{ fill: cursor, stroke: "none" }} content={({ active, payload, label }) => active && payload?.length ? (
      <Box title={String(label)} lines={payload.map((p, i) => ({
        label: String(p.name), color: colors[i], value: p.value === null || p.value === undefined ? "無資料" : yFmt(Number(p.value)),
      }))} />
    ) : null} />
  );
  const legend = !single && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 11, paddingTop: 8 }} formatter={(v) => <span style={{ color: c.ink2 }}>{v}</span>} />;
  const hi = single ? argmax(rows.map((r) => (r[series[0].key] as number | null))) : -1;
  const focus = { chip: sapphire.chip, chipInk: sapphire.chipInk, ink: c.ink2 };
  const cells = single && rows.map((_, i) => <Cell key={i} fill={i === hi ? `url(#${fill}-0)` : sapphire.muted} />);
  return (
    <ResponsiveContainer width="100%" height={height}>
      {horizontal ? (
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: single ? 64 : 16, bottom: 0, left: 8 }} barGap={3} barCategoryGap="30%">
          <BarFills id={fill} colors={colors} horizontal solo={single ? sapphire : undefined} />
          <CartesianGrid stroke={grid} strokeDasharray="3 4" horizontal={false} />
          <XAxis type="number" tick={c.tick} tickLine={false} axisLine={false} tickFormatter={yFmt} domain={[0, single ? max : "auto"]} />
          <YAxis type="category" dataKey={x} tick={c.tick} tickLine={false} axisLine={false} width={190} interval={0}
            tickFormatter={(v: string) => (v.length > 16 ? `${v.slice(0, 15)}…` : v)} />
          {tooltip}
          {legend}
          {series.map((s, i) => (
            <Bar key={s.key} dataKey={s.key} name={s.label} fill={`url(#${fill}-${i})`} radius={single ? 8 : [0, 6, 6, 0]} maxBarSize={single ? 14 : 10}>
              {cells}
              {single && <LabelList dataKey={s.key} content={(p) => focusLabel(p as LabelProps, hi, yFmt, focus, { horizontal: true })} />}
            </Bar>
          ))}
        </BarChart>
      ) : (
        <BarChart data={rows} margin={{ top: single ? 34 : 8, right: 16, bottom: 0, left: 4 }} barGap={3} barCategoryGap="28%">
          <BarFills id={fill} colors={colors} solo={single ? sapphire : undefined} />
          <CartesianGrid stroke={grid} strokeDasharray="3 4" vertical={false} />
          <XAxis dataKey={x} tick={c.tick} tickLine={false} axisLine={false} tickMargin={8} interval={0} />
          <YAxis tick={c.tick} tickLine={false} axisLine={false} width={60} tickFormatter={yFmt} />
          <ReferenceLine y={0} stroke={c.axis} />
          {tooltip}
          {legend}
          {series.map((s, i) => (
            <Bar key={s.key} dataKey={s.key} name={s.label} fill={`url(#${fill}-${i})`} radius={single ? [10, 10, 4, 4] : [6, 6, 0, 0]} maxBarSize={single ? 36 : 18}>
              {cells}
              {single && <LabelList dataKey={s.key} content={(p) => focusLabel(p as LabelProps, hi, yFmt, focus)} />}
            </Bar>
          ))}
        </BarChart>
      )}
    </ResponsiveContainer>
  );
}

/** Histogram-like bars where each bar carries its own label (single series). */
export function SimpleBars({ rows, yFmt, height = 220, colorIndex = 0, label }:
  { rows: { name: string; value: number | null; n?: number }[]; yFmt: (v: number) => string; height?: number; colorIndex?: number; label: string }) {
  const c = useChartTheme();
  const fill = `sbars-${useId().replace(/:/g, "")}`;
  const sapphire = useSapphire();
  const color = colorIndex === 0 ? sapphire.deep : c.series[colorIndex];
  const grid = colorIndex === 0 ? sapphire.grid : c.grid, cursor = colorIndex === 0 ? sapphire.cursor : c.cursor;
  const solo = colorIndex === 0;
  const hi = argmax(rows.map((r) => r.value));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={rows} margin={{ top: 34, right: 16, bottom: 0, left: 4 }} barCategoryGap="24%">
        <BarFills id={fill} colors={[color]} solo={colorIndex === 0 ? sapphire : undefined} />
        <CartesianGrid stroke={grid} strokeDasharray="3 4" vertical={false} />
        <XAxis dataKey="name" tick={c.tick} tickLine={false} axisLine={false} tickMargin={8} interval={0} />
        <YAxis tick={c.tick} tickLine={false} axisLine={false} width={48} tickFormatter={yFmt} />
        <ReferenceLine y={0} stroke={c.axis} />
        <Tooltip cursor={{ fill: cursor, stroke: "none" }} content={({ active, payload, label: l }) => active && payload?.length ? (
          <Box title={String(l)} lines={[{ label, color, value: payload[0].value === null ? "無資料" : yFmt(Number(payload[0].value)) },
            ...(payload[0].payload.n !== undefined ? [{ label: "企業數", value: String(payload[0].payload.n) }] : [])]} />
        ) : null} />
        <Bar dataKey="value" name={label} fill={`url(#${fill}-0)`} radius={[10, 10, 4, 4]} minPointSize={(v) => (v ? 3 : 0)}>
          {rows.map((_, i) => <Cell key={i} fill={i === hi ? `url(#${fill}-0)` : solo ? sapphire.muted : color} fillOpacity={i === hi || solo ? 1 : 0.4} />)}
          <LabelList dataKey="value" content={(p) => focusLabel(p as LabelProps, hi, yFmt, { chip: sapphire.chip, chipInk: sapphire.chipInk, ink: c.ink2 })} />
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
  const s1 = useSapphire();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ScatterChart margin={{ top: 8, right: 16, bottom: 16, left: 4 }}>
        <CartesianGrid stroke={s1.grid} strokeDasharray="3 4" />
        <XAxis type="number" dataKey="x" name={xLabel} tick={c.tick} tickLine={false} axisLine={false} domain={[0, 100]}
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
        <Scatter data={points} fill={s1.deep} fillOpacity={0.55} stroke={c.dot} strokeWidth={1}
          onClick={(p: { payload?: { code: string } }) => p.payload && onPick?.(p.payload.code)} isAnimationActive={false}
          style={{ cursor: onPick ? "pointer" : undefined }} />
      </ScatterChart>
    </ResponsiveContainer>
  );
}

/** Similarity matrix (0–1) as an SVG heatmap: one hue, light → dark; every cell is labelled. */
export function Heatmap({ labels, matrix, height }: { labels: string[]; matrix: (number | null)[][]; height?: number }) {
  const c = useChartTheme();
  const s1 = useSapphire();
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
              fill={v === null ? c.grid : s1.deep} fillOpacity={v === null ? 0.5 : 0.1 + 0.85 * t}>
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
