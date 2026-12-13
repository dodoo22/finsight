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
      {lines.map((l, i) => (
        <div key={`${i}-${l.label}`} className="flex items-center gap-2 text-ink-2">
          {l.color && <span className="inline-block h-2 w-2 rounded-full" style={{ background: l.color }} />}
          <span className="flex-1">{l.label}</span>
          <span className="tabular font-medium text-ink">{l.value}</span>
        </div>
      ))}
    </div>
  );
}

/** Several lines over a shared x (dates or numeric settings). Values null = gap. One line is drawn in sapphire with a soft wash. */
export function Lines({ rows, x, series, yFmt, xFmt = (v) => String(v), height = 280, zero, reversed, dots, colors: fixed }:
  { rows: Record<string, string | number | null>[]; x: string; series: { key: string; label: string; dashed?: boolean }[];
    yFmt: (v: number) => string; xFmt?: (v: string | number) => string; height?: number; zero?: boolean; reversed?: boolean; dots?: boolean;
    /** colour per series when entities must keep their colour while others are toggled (colour follows the entity) */
    colors?: string[] }) {
  const c = useChartTheme();
  const s1 = useSapphire();
  const wash = `wash-${useId().replace(/:/g, "")}`;
  const single = series.length === 1 && !fixed;
  const colors = fixed ?? (single ? [s1.deep] : series.map((_, i) => c.series[i % c.series.length]));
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
          <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={colors[i]} strokeWidth={2.25} strokeDasharray={s.dashed ? "5 4" : undefined}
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

/** Signed values per category as horizontal bars around zero (correlations, returns). Positive = sapphire,
 *  negative = the second series hue; `weak` bars (e.g. not significant) are drawn faint. Every bar carries its value. */
export function SignedBars({ rows, fmt, height, domain, valueLabel, onPick, refLine }:
  { rows: { name: string; value: number | null; weak?: boolean; mark?: string; detail?: string[]; key?: string }[];
    fmt: (v: number) => string; height?: number; domain?: [number, number]; valueLabel: string;
    onPick?: (key: string) => void; refLine?: { value: number; label: string } }) {
  const c = useChartTheme();
  const s1 = useSapphire();
  const neg = c.negative;
  const data = rows.filter((r) => r.value !== null);
  const m = Math.max(1e-9, ...data.map((r) => Math.abs(r.value as number)), refLine ? Math.abs(refLine.value) : 0);
  const dom = domain ?? [-m * 1.15, m * 1.15];
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(120, data.length * 30 + 30)}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 70, bottom: 0, left: 8 }} barCategoryGap="28%">
        <CartesianGrid stroke={s1.grid} strokeDasharray="3 4" horizontal={false} />
        <XAxis type="number" domain={dom} tick={c.tick} tickLine={false} axisLine={false} tickFormatter={fmt} />
        <YAxis type="category" dataKey="name" tick={c.tick} tickLine={false} axisLine={false} width={190} interval={0}
          tickFormatter={(v: string) => (v.length > 16 ? `${v.slice(0, 15)}…` : v)} />
        <ReferenceLine x={0} stroke={c.axis} />
        {refLine && <ReferenceLine x={refLine.value} stroke={c.ink2} strokeDasharray="4 4"
          label={{ value: refLine.label, position: "top", fill: c.ink2, fontSize: 11 }} />}
        <Tooltip cursor={{ fill: s1.cursor, stroke: "none" }} content={({ active, payload }) => active && payload?.length ? (
          <Box title={String(payload[0].payload.name)} lines={[
            { label: valueLabel, value: fmt(Number(payload[0].value)) },
            ...((payload[0].payload.detail as string[] | undefined) ?? []).map((d) => ({ label: d.split("：")[0], value: d.split("：").slice(1).join("：") }))
              .filter((l) => l.label !== valueLabel),  // the measure shown on the bar is already the first line
          ]} />
        ) : null} />
        <Bar dataKey="value" name={valueLabel} radius={6} maxBarSize={14} isAnimationActive={false}
          onClick={(d: { payload?: { key?: string } }) => d.payload?.key && onPick?.(d.payload.key)} style={{ cursor: onPick ? "pointer" : undefined }}>
          {data.map((r, i) => <Cell key={i} fill={(r.value as number) >= 0 ? s1.deep : neg} fillOpacity={r.weak ? 0.3 : 0.9} />)}
          <LabelList dataKey="value" content={(p) => {
            const q = p as LabelProps & { index?: number };
            const v = Number(q.value), r = data[q.index ?? 0];
            const x = Number(q.x) + (v >= 0 ? Number(q.width) + 6 : Number(q.width) - 6);
            return <text x={x} y={Number(q.y) + Number(q.height) / 2 + 4} fontSize={11} fill={c.ink2} textAnchor={v >= 0 ? "start" : "end"}>
              {fmt(v)}{r?.mark ? ` ${r.mark}` : ""}</text>;
          }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Rows × columns of signed values (e.g. correlation per item and industry). Two hues around a neutral 0; every cell is
 *  labelled; null cells show their own text (not applicable, too few companies). */
export function DivergingHeatmap({ rows, cols, value, text, fmt, max = 1, onPick, title }:
  { rows: { key: string; label: string }[]; cols: { key: string; label: string }[];
    value: (r: string, c: string) => number | null; text?: (r: string, c: string) => string | null;
    fmt: (v: number) => string; max?: number; onPick?: (row: string, col: string) => void; title?: (r: string, c: string) => string }) {
  const c = useChartTheme();
  const s1 = useSapphire();
  const neg = c.negative;
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-1 text-[12px]">
        <thead>
          <tr>
            <th />
            {cols.map((k) => <th key={k.key} className="min-w-[92px] px-1 pb-1 text-center font-medium text-ink-3">{k.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <th className="max-w-[220px] truncate pr-2 text-right font-normal text-ink-2" title={r.label}>{r.label}</th>
              {cols.map((k) => {
                const v = value(r.key, k.key);
                const t = v === null ? Math.min(1, 0) : Math.min(1, Math.abs(v) / max);
                const bg = v === null ? undefined : v >= 0 ? s1.deep : neg;
                return (
                  <td key={k.key} className="p-0">
                    <button type="button" onClick={() => onPick?.(r.key, k.key)} title={title?.(r.key, k.key)}
                      className={`tabular h-8 w-full rounded-md px-2 text-center ${v === null ? "bg-well text-ink-3" : ""} ${onPick ? "cursor-pointer hover:ring-2 hover:ring-accent" : "cursor-default"}`}
                      style={v === null ? undefined : { background: `color-mix(in srgb, ${bg} ${Math.round(10 + 75 * t)}%, transparent)`, color: t > 0.6 ? "#ffffff" : "var(--color-ink)" }}>
                      {v === null ? (text?.(r.key, k.key) ?? "—") : fmt(v)}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Share of pass / fail / missing per row as one 100 % bar; each segment has its label in the legend and tooltip. */
export function ShareBars({ rows }: { rows: { key: string; label: string; parts: { label: string; value: number | null; tone: "good" | "bad" | "warn" }[] }[] }) {
  const tone = { good: "bg-good", bad: "bg-bad", warn: "bg-warn" } as const;
  const legend = rows[0]?.parts ?? [];
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-3 text-[11.5px] text-ink-2">
        {legend.map((p) => <span key={p.label} className="inline-flex items-center gap-1.5"><span className={`inline-block h-2 w-2 rounded-full ${tone[p.tone]}`} />{p.label}</span>)}
      </div>
      {rows.map((r) => (
        <div key={r.key} className="grid grid-cols-[minmax(0,220px)_1fr] items-center gap-3 text-[12px]">
          <span className="truncate text-right text-ink-2" title={r.label}>{r.label}</span>
          <div className="flex h-4 overflow-hidden rounded-full bg-well">
            {r.parts.map((p) => p.value ? (
              <div key={p.label} className={`${tone[p.tone]} h-full border-r-2 border-[var(--color-glass-2,white)] last:border-r-0`} style={{ width: `${p.value * 100}%` }}
                title={`${r.label}｜${p.label} ${(p.value * 100).toFixed(1)}%`} />
            ) : null)}
          </div>
        </div>
      ))}
    </div>
  );
}
