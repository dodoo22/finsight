"use client";

// 多策略比較: same data, dates, capital and costs for every strategy (plus the Piotroski baseline).

import { useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, Select, Tabs } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { incompleteMetricKey, metricKeyFor, metricKeyName, num, pct, useLabJob, type Experiment, type LabMeta, type Stat as St, type StrategyRef } from "@/lib/lab";
import { fmtMetric, type MetricRankInfo } from "./MetricRank";
import type { Bench, Portfolio } from "./BacktestTab";
import { Bars, Heatmap, Lines, useSeriesLegend } from "./charts";
import { IndustryStudy } from "./IndustryStudy";
import {
  ChartFrame, CompanyLink, DataTable, DEFAULT_SELECTION, Definitions, Insufficient, JobBar, keyRef, MethodNotes, pickPortfolio,
  PortfolioFields, refKey, ResultHeader, SelectionFields, type PortfolioValue, type SelectionValue,
} from "./common";

interface StratResult {
  key: string; name: string; version: number | null; error: string | null; selection_rule: string; selected_count: number;
  insufficient: boolean; codes: string[]; industry_distribution: { industry: string; count: number }[];
  characteristics: Record<string, St>; portfolio: Portfolio;
  followup: { base_year: string; years: string[]; summary: Record<string, Record<string, St>> };
  pit?: { latest_annual: string; latest_annual_available_on: string }; universe_size?: number;
  completeness?: { enabled: boolean; applicable: boolean; universe?: number; excluded?: number };
  metric_rank?: MetricRankInfo | null;
  sample?: {
    common: number | null; universe: number; hard_fail: number | null; insufficient: number; eligible: number | null; eligible_label: string;
    population: number | null; with_return: number | null; with_roe_next: number | null;
  };
  cutoff_ties?: CutoffTies | null;
  population?: {
    n: number | null; definition: string; next_fiscal_year: string | null; candidates?: number; n_roe_next?: number; no_price?: number; ranking_note?: string;
    spearman_return: Rho; spearman_roe_next: Rho;
    groups: { group: string; label: string; n: number; value_range: [number, number] | null; return_median: number | null; roe_next_median: number | null; roe_next_n: number }[];
  };
  positions: { code: string; name: string; score: number | null; return_pct: number | null; excluded: string | null }[];
}
interface CompareData {
  strategies: StratResult[]; keys: string[]; jaccard: (number | null)[][]; common: string[]; unique: Record<string, string[]>;
  names: Record<string, string>; benchmark: Bench; min_selected: number; settings_note: string;
  common_sample?: {
    enabled: boolean; universe?: number; common?: number; excluded?: number; note?: string;
    per_strategy?: { key: string; name: string; evaluable: number; not_evaluable: number }[];
    excluded_companies?: { code: string; name: string; not_evaluable_by: string[] }[];
  };
}

const CHAR_LABEL: Record<string, [string, "pct" | "x" | "amt"]> = {
  roe: ["ROE", "pct"], roa: ["ROA", "pct"], gross_margin: ["毛利率", "pct"], operating_margin: ["營業利益率", "pct"],
  revenue_growth: ["營收成長率", "pct"], debt_ratio: ["負債比率", "pct"], current_ratio: ["流動比率", "x"],
  operating_cash_flow: ["營業現金流", "amt"], net_income: ["稅後淨利", "amt"], pe: ["本益比", "x"], pb: ["股價淨值比", "x"],
  dividend_yield: ["殖利率", "pct"],
};
const fmtChar = (k: string, v: number | null | undefined) => {
  if (v === null || v === undefined) return "—";
  const t = CHAR_LABEL[k]?.[1];
  return t === "pct" ? `${v.toFixed(1)}%` : t === "amt" ? `${(v / 1e5).toFixed(1)} 億` : v.toFixed(2);
};

export function CompareTab({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  // 全市場比較 (the original comparison) and 產業研究 (industry-specific study) share this tab
  const [mode, setMode] = useState<"market" | "industry">(initial?.industries ? "industry" : "market");
  return (
    <div className="space-y-4">
      <Tabs small value={mode} onChange={setMode} items={[{ value: "market", label: "全市場比較" }, { value: "industry", label: "產業研究" }]} />
      {mode === "market" ? <MarketCompare meta={meta} initial={initial?.industries ? undefined : initial} onOpen={onOpen} />
        : <IndustryStudy meta={meta} initial={initial?.industries ? initial : undefined} onOpen={onOpen} />}
    </div>
  );
}

function MarketCompare({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  const init = initial as Record<string, never> | undefined;
  const [picked, setPicked] = useState<string[]>(
    init?.strategies ? (init.strategies as StrategyRef[]).map(refKey) : [...meta.strategies.slice(0, 2).map((s) => `s:${s.id}`), "b:piotroski"]);
  const [period, setPeriod] = useState<{ start: string; end: string }>(init?.period ?? { start: "2023-04-01", end: "2024-04-01" });
  const [selection, setSelection] = useState<SelectionValue>(init?.selection ?? DEFAULT_SELECTION);
  const [pf, setPf] = useState<PortfolioValue>(() => pickPortfolio(init));
  const [minSel, setMinSel] = useState<number>(init?.min_selected ?? 5);
  const [common, setCommon] = useState<boolean>(init?.common_sample ?? false);
  const [extra, setExtra] = useState<string>(() => { const m = meta.rank_metrics?.[0]; return m ? metricKeyFor(m) : ""; });
  const [name, setName] = useState("");
  const [expId, setExpId] = useState<number | null>(null);
  const job = useLabJob();
  const options = [...meta.strategies.map((s) => ({ k: `s:${s.id}`, label: `${s.name}（v${s.version}）` })),
    ...meta.baselines.map((b) => ({ k: `b:${b.key}`, label: b.name })),
    ...picked.filter((k) => k.startsWith("b:metric:") && !meta.baselines.some((b) => `b:${b.key}` === k))
      .map((k) => ({ k, label: metricKeyName(meta, k.slice(2)) }))];
  const invalid = picked.length < 2 || picked.length > 8 || !period.start || period.end <= period.start;

  async function run() {
    const id = await job.start("compare", name, { strategies: picked.map(keyRef), period, selection, min_selected: minSel, common_sample: common, ...pf });
    if (id) { setExpId(id); onOpen?.(id); }
  }
  return (
    <div className="space-y-5">
      <Card title="參數設定" subtitle="所有策略使用相同的資料集、選股日、觀察期間、資金與交易成本。">
        <div className="mb-4">
          <div className="mb-1.5 text-[12px] font-medium text-ink-3">比較的策略（2–8 個）</div>
          <div className="flex flex-wrap gap-2">
            {options.map((o) => {
              const on = picked.includes(o.k);
              return (
                <label key={o.k} className={`flex cursor-pointer items-center gap-2 rounded-lg px-3 py-1.5 text-[13px] shadow-[inset_0_0_0_1px_var(--color-line-strong)] ${on ? "bg-well text-ink" : "text-ink-2"}`}>
                  <input type="checkbox" checked={on} onChange={(e) => setPicked(e.target.checked ? [...picked, o.k] : picked.filter((x) => x !== o.k))} />{o.label}
                </label>
              );
            })}
          </div>
          {!!meta.rank_metrics?.length && (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[13px] text-ink-2">
              <span className="text-[12px] text-ink-3">加入其他單一指標排名：</span>
              <Select className="w-44" value={extra.split(":")[1]} onChange={(e) => {
                const m = meta.rank_metrics?.find((x) => x.key === e.target.value);
                if (m) setExtra(metricKeyFor(m));
              }}>
                {meta.rank_metrics.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}
              </Select>
              <Select className="w-28" value={extra.split(":")[2]} onChange={(e) => setExtra(`metric:${extra.split(":")[1]}:${e.target.value}`)}
                title={incompleteMetricKey(extra) ? "此指標沒有預設方向，請自行選擇" : undefined}>
                {incompleteMetricKey(extra) && <option value="" disabled>請選擇方向</option>}
                <option value="desc">由高至低</option>
                <option value="asc">由低至高</option>
              </Select>
              <Button size="sm" variant="secondary" disabled={!extra || incompleteMetricKey(extra) || picked.includes(`b:${extra}`)} onClick={() => setPicked([...picked, `b:${extra}`])}>加入比較</Button>
            </div>
          )}
          <label className="mt-3 flex items-center gap-2 text-[13px] text-ink-2" title="只使用每個待比較策略都能評估的企業，確保比較公平">
            <input type="checkbox" checked={common} onChange={(e) => setCommon(e.target.checked)} />
            共同有效樣本：僅使用所有待比較策略皆可評估的企業（結果會列出排除家數與原因）
          </label>
        </div>
        <div className="grid gap-4 md:grid-cols-3 lg:grid-cols-4">
          <Field label="選股日"><Input type="date" value={period.start} onChange={(e) => setPeriod({ ...period, start: e.target.value })} /></Field>
          <Field label="觀察期結束"><Input type="date" value={period.end} onChange={(e) => setPeriod({ ...period, end: e.target.value })} /></Field>
          <SelectionFields value={selection} onChange={setSelection} piotroski={picked.includes("b:piotroski")} rank={picked.some((k) => k.startsWith("b:metric:"))} />
          <Field label="入選家數下限" hint="少於此數只標示提醒，不會補入其他企業">
            <Input type="number" min={1} max={100} value={minSel} onChange={(e) => setMinSel(Number(e.target.value))} />
          </Field>
          <PortfolioFields meta={meta} value={pf} onChange={setPf} />
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="實驗名稱（可留白）" className="w-64" />
          <Button variant="primary" onClick={run} loading={job.running} disabled={invalid || job.running}>執行比較</Button>
          {invalid && <span className="text-xs text-ink-3">請選 2–8 個策略，且結束日晚於選股日</span>}
        </div>
        <div className="mt-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
      </Card>
      {expId && <Loader id={expId} />}
    </div>
  );
}

function Loader({ id }: { id: number }) {
  const { data, error } = useApi<Experiment<CompareData>>(`/api/lab/experiments/${id}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入結果…" />;
  return <CompareResult exp={data} />;
}

export function CompareResult({ exp }: { exp: Experiment<CompareData> }) {
  const r = exp.result;
  const p = exp.params as { period: { start: string; end: string } };
  const period = `${p.period.start} – ${p.period.end}`;
  const src = exp.meta.data_source_label;
  const ss = r.strategies;
  const charted = ss.filter((s) => s.portfolio?.nav?.length > 1).slice(0, r.benchmark.available ? 5 : 6);
  const lineSeries = [...charted.map((s) => ({ key: s.key, label: s.name })), ...(r.benchmark.available && r.benchmark.nav ? [{ key: "__bm", label: "大盤總報酬" }] : [])];
  const legend = useSeriesLegend(lineSeries.map((s) => s.label));
  const dates = new Map<string, Record<string, string | number | null>>();
  for (const s of charted) for (const x of s.portfolio.nav) (dates.get(x.date) ?? dates.set(x.date, { date: x.date }).get(x.date)!)[s.key] = x.cum_return_pct;
  for (const x of r.benchmark.nav ?? []) (dates.get(x.date) ?? dates.set(x.date, { date: x.date }).get(x.date)!).__bm = x.cum_return_pct;
  const navRows = [...dates.values()].sort((a, b) => String(a.date).localeCompare(String(b.date)));

  // industry share of the top industries across strategies
  const tot = new Map<string, number>();
  for (const s of ss) for (const d of s.industry_distribution) tot.set(d.industry, (tot.get(d.industry) ?? 0) + d.count);
  const topInd = [...tot.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10).map(([k]) => k);
  const indSeries = ss.filter((s) => s.selected_count > 0).slice(0, 6);
  const indLegend = useSeriesLegend(indSeries.map((s) => s.name));
  const indRows = topInd.map((ind) => {
    const row: Record<string, string | number | null> = { industry: ind };
    for (const s of indSeries) row[s.key] = ((s.industry_distribution.find((d) => d.industry === ind)?.count ?? 0) / s.selected_count) * 100;
    return row;
  });
  const nameOf = (k: string) => ss.find((s) => s.key === k)?.name ?? k;

  return (
    <div className="space-y-5">
      <ResultHeader exp={exp} />
      <p className="text-[13px] text-ink-3">{r.settings_note}</p>
      <CommonSampleNote c={r.common_sample} />
      <DataTable rows={ss} rowKey={(s) => s.key} cols={[
        { key: "n", label: "策略", value: (s) => s.name, render: (s) => <span>{s.name}{s.version ? <span className="ml-1 text-xs text-ink-3">v{s.version}</span> : null}</span> },
        { key: "sel", label: "入選", align: "right", value: (s) => s.selected_count,
          render: (s) => s.error ? <span className="text-bad-ink">{s.error}</span> : <span className="inline-flex items-center gap-1.5">{s.selected_count}{s.insufficient && <Insufficient n={s.selected_count} min={r.min_selected} />}</span> },
        { key: "ret", label: "總報酬", align: "right", value: (s) => s.portfolio?.total_return_pct, render: (s) => pct(s.portfolio?.total_return_pct) },
        { key: "ann", label: "年化", align: "right", value: (s) => s.portfolio?.annualized_pct, render: (s) => pct(s.portfolio?.annualized_pct) },
        { key: "mdd", label: "最大回撤", align: "right", value: (s) => s.portfolio?.max_drawdown_pct, render: (s) => pct(s.portfolio?.max_drawdown_pct) },
        { key: "vol", label: "波動率", align: "right", value: (s) => s.portfolio?.volatility_pct, render: (s) => s.portfolio?.volatility_pct === null ? "—" : `${num(s.portfolio?.volatility_pct, 1)}%` },
        { key: "sh", label: "Sharpe", align: "right", value: (s) => s.portfolio?.sharpe, render: (s) => num(s.portfolio?.sharpe) },
        { key: "rule", label: "入選方式", render: (s) => <span className="text-xs text-ink-3">{s.selection_rule}</span> },
        { key: "inc", label: "條件不完整", align: "right", value: (s) => s.completeness?.excluded ?? null,
          render: (s) => s.completeness?.applicable ? <span className="text-xs text-ink-3" title={s.completeness.enabled ? "已排除" : "未排除，分數只以可評估條件計算"}>{s.completeness.excluded ?? 0} 家{s.completeness.enabled ? "（已排除）" : ""}</span> : <span className="text-xs text-ink-3">—</span> },
      ]} />
      <div className="text-[13px] text-ink-3">
        大盤（{r.benchmark.label}）：{r.benchmark.available ? `總報酬 ${pct(r.benchmark.total_return_pct)}・年化 ${pct(r.benchmark.annualized_pct)}・最大回撤 ${pct(r.benchmark.max_drawdown_pct)}` : `無法取得——${r.benchmark.reason}`}
      </div>

      {ss.some((s) => s.population?.n) && (
        <>
        <Card title="各策略的樣本數" subtitle="由左至右逐步縮小：共同有效樣本 → 策略自身的篩選（規則策略保留原本的硬性條件，未修改）→ 分析母體 → 有後續報酬／隔年 ROE 的企業。">
          <DataTable rows={ss.filter((s) => !s.error && s.sample)} rowKey={(s) => s.key} cols={[
            { key: "n", label: "策略", value: (s) => s.name },
            { key: "c", label: "共同有效樣本", align: "right", value: (s) => s.sample?.common ?? null, render: (s) => s.sample?.common ?? "未啟用" },
            { key: "u", label: "評估母體", align: "right", value: (s) => s.sample?.universe ?? null },
            { key: "hf", label: "未通過硬性條件", align: "right", value: (s) => s.sample?.hard_fail ?? null, render: (s) => s.sample?.hard_fail ?? "—（無硬性條件）" },
            { key: "e", label: "可進入分析", align: "right", value: (s) => s.sample?.eligible ?? null,
              render: (s) => <span title={s.sample?.eligible_label}>{s.sample?.eligible ?? "—"} <span className="text-xs text-ink-3">{s.sample?.eligible_label}</span></span> },
            { key: "r", label: "有後續報酬", align: "right", value: (s) => s.sample?.with_return ?? null,
              render: (s) => <span title={s.population?.no_price ? `${s.population.no_price} 家沒有股價` : undefined}>{s.sample?.with_return ?? "—"}</span> },
            { key: "roe", label: "有隔年 ROE", align: "right", value: (s) => s.sample?.with_roe_next ?? null },
            { key: "t", label: "第 N 名同分", render: (s) => s.cutoff_ties ? <TieNote t={s.cutoff_ties} /> : <span className="text-xs text-ink-3">—</span> },
          ]} />
        </Card>
        <Card title="排名與後續表現" subtitle={(ss.find((s) => s.population?.ranking_note)?.population?.ranking_note ?? "") + " 高／中／低組為依排名三等分。單一指標排名以原始數值排序。"}>
          <DataTable rows={ss.filter((s) => !s.error && s.population)} rowKey={(s) => s.key} cols={[
            { key: "n", label: "策略", value: (s) => s.name },
            { key: "pn", label: "分析母體", align: "right", value: (s) => s.population?.n ?? null, render: (s) => <span title={s.population?.definition}>{s.population?.n ?? "—"}</span> },
            { key: "rr", label: "ρ 排名 vs 報酬", align: "right", value: (s) => s.population?.spearman_return.rho ?? null,
              render: (s) => rho(s.population?.spearman_return) },
            { key: "rrp", label: "p 值", align: "right", value: (s) => s.population?.spearman_return.p_value ?? null, render: (s) => pv(s.population?.spearman_return) },
            { key: "re", label: `ρ 排名 vs 隔年 ROE`, align: "right", value: (s) => s.population?.spearman_roe_next.rho ?? null,
              render: (s) => rho(s.population?.spearman_roe_next) },
            { key: "rep", label: "p 值", align: "right", value: (s) => s.population?.spearman_roe_next.p_value ?? null, render: (s) => pv(s.population?.spearman_roe_next) },
            ...(["high", "mid", "low"] as const).map((g) => ({
              key: `roe_${g}`, label: `${{ high: "高", mid: "中", low: "低" }[g]}組隔年 ROE 中位數`, align: "right" as const,
              value: (s: StratResult) => s.population?.groups.find((x) => x.group === g)?.roe_next_median ?? null,
              render: (s: StratResult) => {
                const x = s.population?.groups.find((y) => y.group === g);
                if (!x) return "—";
                const range = s.metric_rank && x.value_range ? `${fmtMetric(x.value_range[0], s.metric_rank.unit)}–${fmtMetric(x.value_range[1], s.metric_rank.unit)}` : null;
                return <span title={range ? `${s.metric_rank!.metric_name} ${range}` : undefined}>{pct(x.roe_next_median).replace("+", "")} <span className="text-xs text-ink-3">({x.roe_next_n})</span></span>;
              },
            })),
            { key: "fy", label: "隔年", render: (s) => s.population?.next_fiscal_year ? `FY${s.population.next_fiscal_year}` : "尚未公告" },
          ]} />
        </Card>
        </>
      )}

      {navRows.length > 1 && (
        <ChartFrame title="累積報酬比較（含股利）" unit="%" period={period} source={src} legend={legend}
          subtitle={ss.filter((s) => s.portfolio?.nav?.length > 1).length > charted.length ? "圖上最多顯示 6 條線，其餘見上表" : undefined}>
          <Lines rows={navRows} x="date" series={lineSeries} yFmt={(v) => `${v.toFixed(0)}%`} xFmt={(d) => String(d).slice(0, 7)} zero height={320} />
        </ChartFrame>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <ChartFrame title="入選名單重疊（Jaccard）" period={period} source={src} subtitle="1 = 名單完全相同">
          <Heatmap labels={r.keys.map(nameOf)} matrix={r.jaccard} />
        </ChartFrame>
        <Card title="共同與獨有企業">
          <div className="space-y-3 text-[13px]">
            <div>
              <div className="mb-1 text-xs font-medium text-ink-3">所有策略都入選（{r.common.length}）</div>
              <div className="flex flex-wrap gap-x-3 gap-y-1">{r.common.length ? r.common.map((c) => <CompanyLink key={c} code={c} name={r.names[c]} asOf={p.period.start} />) : <span className="text-ink-3">無</span>}</div>
            </div>
            {r.keys.map((k) => (
              <div key={k}>
                <div className="mb-1 text-xs font-medium text-ink-3">只有「{nameOf(k)}」入選（{r.unique[k]?.length ?? 0}）</div>
                <div className="flex max-h-28 flex-wrap gap-x-3 gap-y-1 overflow-y-auto">
                  {(r.unique[k] ?? []).slice(0, 80).map((c) => <CompanyLink key={c} code={c} name={r.names[c]} asOf={p.period.start} />)}
                  {(r.unique[k]?.length ?? 0) > 80 && <span className="text-ink-3">…另 {(r.unique[k].length - 80)} 家（見 CSV）</span>}
                  {!r.unique[k]?.length && <span className="text-ink-3">無</span>}
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {indRows.length > 0 && (
        <ChartFrame title="入選企業的產業分布（前 10 大產業）" unit="占該策略入選家數 %" period={period} source={src} legend={indLegend}>
          <Bars horizontal rows={indRows} x="industry" series={indSeries.map((s) => ({ key: s.key, label: s.name }))} yFmt={(v) => `${v.toFixed(0)}%`} height={Math.max(260, topInd.length * 34)} />
        </ChartFrame>
      )}

      <Card title="入選企業的財務特性（選股日當時，中位數）" subtitle="括號內為有資料的企業數。">
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead><tr><th className="py-2 text-left text-xs font-medium text-ink-3">指標</th>
              {ss.map((s) => <th key={s.key} className="py-2 text-right text-xs font-medium text-ink-3">{s.name}</th>)}</tr></thead>
            <tbody>
              {Object.keys(CHAR_LABEL).map((k) => (
                <tr key={k} className="border-t border-line">
                  <td className="py-2 text-ink-2">{CHAR_LABEL[k][0]}</td>
                  {ss.map((s) => <td key={s.key} className="tabular py-2 text-right">{fmtChar(k, s.characteristics?.[k]?.median)} <span className="text-xs text-ink-3">({s.characteristics?.[k]?.n ?? 0})</span></td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="後續財務表現（中位數）" subtitle="選股基準年度與其後已公告年度。">
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead><tr><th className="py-2 text-left text-xs font-medium text-ink-3">策略</th><th className="py-2 text-left text-xs font-medium text-ink-3">指標</th>
              {(ss[0]?.followup ? [ss[0].followup.base_year, ...ss[0].followup.years] : []).map((y) => <th key={y} className="py-2 text-right text-xs font-medium text-ink-3">FY{y}</th>)}</tr></thead>
            <tbody>
              {ss.flatMap((s) => (["roe", "roa"] as const).map((m) => (
                <tr key={s.key + m} className="border-t border-line">
                  <td className="py-2">{m === "roe" ? s.name : ""}</td>
                  <td className="py-2 text-ink-2">{m.toUpperCase()}</td>
                  {(s.followup ? [s.followup.base_year, ...s.followup.years] : []).map((y) => {
                    const st = s.followup.summary[y]?.[m];
                    return <td key={y} className="tabular py-2 text-right">{st?.median === null || st?.median === undefined ? "—" : `${st.median.toFixed(2)}%`} <span className="text-xs text-ink-3">({st?.n ?? 0})</span></td>;
                  })}
                </tr>
              )))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="各策略入選企業" subtitle="點擊企業可查看選股日當時可取得的原始財報。">
        <div className="grid gap-4 lg:grid-cols-2">
          {ss.map((s) => (
            <div key={s.key}>
              <div className="mb-1.5 flex items-center gap-2 text-[13px] font-medium">{s.name}<Badge>{s.selected_count} 家</Badge></div>
              <DataTable rows={s.positions} rowKey={(x) => x.code} pageSize={10} initialSort={{ key: "score", dir: "desc" }} cols={[
                { key: "co", label: "企業", value: (x) => x.code, render: (x) => <CompanyLink code={x.code} name={x.name} asOf={p.period.start} /> },
                { key: "score", label: "分數", align: "right", value: (x) => x.score, render: (x) => num(x.score, 1) },
                { key: "ret", label: "報酬", align: "right", value: (x) => x.return_pct, render: (x) => x.excluded ? <Badge tone="warn">{x.excluded}</Badge> : pct(x.return_pct) },
              ]} empty="沒有入選企業" />
            </div>
          ))}
        </div>
      </Card>
      <Definitions keys={["total_return", "annualized", "mdd", "volatility", "sharpe", "jaccard"]} />
      <MethodNotes meta={exp.meta} />
    </div>
  );
}

interface Rho { rho?: number | null; p_value: number | null; n?: number; note?: string }
export interface CutoffTies { value: number; field: string; tied: number; included: number; left_out: string[]; rule: string; note: string }

function rho(t?: Rho) {
  if (!t || t.rho === null || t.rho === undefined) return <span title={t?.note}>—</span>;
  return <span>{t.rho.toFixed(3)} <span className="text-xs text-ink-3">n={t.n}</span></span>;
}
function pv(t?: Rho) {
  if (!t || t.p_value === null || t.p_value === undefined) return "—";
  return t.p_value < 0.001 ? "< 0.001" : t.p_value.toFixed(3);
}

export function TieNote({ t }: { t: CutoffTies }) {
  const v = t.field === "score" ? t.value.toFixed(2) : t.field === "f_score" ? `F=${t.value}` : String(Number(t.value.toFixed(4)));
  return (
    <span className="text-xs text-ink-2" title={`${t.rule}。${t.note}${t.left_out.length ? `\n未入選的同分企業：${t.left_out.join("、")}` : ""}`}>
      {t.tied > 1 ? `${v} 有 ${t.tied} 家同分，入選 ${t.included} 家` : "無同分"}
    </span>
  );
}

function CommonSampleNote({ c }: { c?: CompareData["common_sample"] }) {
  if (!c?.enabled) return null;
  return (
    <div className="rounded-lg bg-well px-4 py-2.5 text-[13px] text-ink-2">
      <div>共同有效樣本：母體 {c.universe?.toLocaleString()} 家，所有策略皆可評估 <b className="font-medium text-ink">{c.common?.toLocaleString()}</b> 家，排除 {c.excluded?.toLocaleString()} 家。</div>
      <div className="mt-1 text-[12px] text-ink-3">
        各策略無法評估的家數：{(c.per_strategy ?? []).map((x) => `${x.name} ${x.not_evaluable}`).join("、")}。{c.note}
      </div>
      {!!c.excluded_companies?.length && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-[12px] text-ink-3">排除的企業（列出前 {c.excluded_companies.length} 家）</summary>
          <ul className="mt-1 max-h-64 space-y-0.5 overflow-auto text-[12px]">
            {c.excluded_companies.map((x) => <li key={x.code}><CompanyLink code={x.code} name={x.name} />：無法由 {x.not_evaluable_by.join("、")} 評估</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}
