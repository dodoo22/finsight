"use client";

// 歷史策略驗證: parameters → run (background job) → overview → charts and tables.

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, Select, Stat, Tabs } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { incompleteMetricKey, isMetricKey, num, pct, pval, useLabJob, type Experiment, type LabMeta, type Stat as St, type StrategyRef } from "@/lib/lab";
import { fmtMetric, MetricRankNote, type MetricRankInfo } from "./MetricRank";
import { TieNote, type CutoffTies } from "./CompareTab";
import { Bars, Lines, ScoreScatter, SimpleBars, useSeriesLegend } from "./charts";
import {
  ChartFrame, CompanyLink, CompletenessNote, DataTable, DEFAULT_SELECTION, pickPortfolio, Definitions, JobBar, MethodNotes, PortfolioFields,
  ResultHeader, SelectionFields, StrategySelect, useCompanyDrawer, type Completeness, type PortfolioValue, type SelectionValue,
} from "./common";

// ---------------------------------------------------------------- result types
interface Position {
  code: string; weight: number; excluded: string | null; entry_date: string | null; entry_price: number | null; exit_date: string | null;
  exit_price: number | null; shares: number | null; cost: number | null; cash_dividends: number | null; final_value: number | null;
  return_pct: number | null; flags: string[];
}
interface SelRow {
  code: string; name: string; industry: string; classification: string; score: number | null; rank: number | null; f_score: number | null;
  metric_value?: number | null; metrics: Record<string, number | null>; position?: Position; followup?: Record<string, Record<string, number | null>>;
}
interface Nav { date: string; value: number; cum_return_pct: number }
export interface Portfolio {
  nav: Nav[]; total_return_pct: number | null; annualized_pct: number | null; max_drawdown_pct: number | null; volatility_pct: number | null;
  sharpe: number | null; days: number; start: string | null; end: string | null; short_period?: boolean; invested_count: number; excluded_count: number;
}
export interface Bench { available: boolean; reason?: string; label: string; nav?: Nav[]; total_return_pct?: number | null; annualized_pct?: number | null; max_drawdown_pct?: number | null }
interface Test { rho?: number | null; statistic?: number | null; p_value: number | null; n?: number | number[]; test: string }
interface PeriodResult {
  ok: boolean; error?: string; period: { start: string; end: string };
  pit: { as_of: string; latest_annual: string; latest_quarter: string | null; latest_annual_available_on: string; announce_rule: string };
  universe_size: number; selected_count: number; selection_rule: string; classification_counts: Record<string, number>;
  selected: SelRow[]; portfolio: Portfolio; benchmark: Bench; completeness?: Completeness;
  metric_rank?: MetricRankInfo; cutoff_ties?: CutoffTies | null;
  followup: { base_year: string; years: string[]; summary: Record<string, Record<string, St>>; note: string | null };
  industry_distribution: { industry: string; count: number }[];
  population?: {
    definition: string; n: number; excluded: { code: string; name: string; reason: string }[]; next_fiscal_year: string | null;
    spearman_return: Test; spearman_roe_next: Test;
    groups: { group: string; label: string; n: number; score_range: [number, number] | null; value_range?: [number, number] | null; return: St; roe_next: St }[];
    bins: { range: [number, number]; n: number; return: St; roe_next: St }[];
    kruskal_return: Test; high_vs_low_return: Test;
    scatter: { code: string; name: string; score: number; metric_value?: number | null; return_pct: number | null; roe_next: number | null }[];
    flagged: { code: string; name: string; flags: string[] }[];
  };
}
interface SummaryRow {
  start: string; end: string; base_fy?: string; selected?: number; invested?: number; total_return_pct?: number | null; annualized_pct?: number | null;
  max_drawdown_pct?: number | null; volatility_pct?: number | null; sharpe?: number | null; benchmark_return_pct?: number | null;
  spearman_return?: number | null; spearman_p?: number | null; population_n?: number; error?: string;
}
export interface BacktestResultData {
  periods: PeriodResult[]; summary: SummaryRow[]; limitations: string[];
  aggregate: { periods_ok: number; total_return: St; excess_vs_benchmark: St; spearman_return: St };
}

const FOLLOW_LABEL: Record<string, string> = { roa: "ROA", roe: "ROE", operating_cash_flow: "營業現金流", net_income: "稅後淨利" };
const fmtFollow = (k: string, v: number | null | undefined) =>
  v === null || v === undefined ? "—" : k === "roa" || k === "roe" ? `${v.toFixed(2)}%` : `${(v / 1e5).toFixed(1)} 億`;

// ---------------------------------------------------------------- form
interface PeriodIn { start: string; end: string }

function addMonths(iso: string, m: number) {
  const d = new Date(`${iso}T00:00:00`);
  d.setMonth(d.getMonth() + m);
  return d.toISOString().slice(0, 10);
}

export function BacktestTab({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  const init = initial as Record<string, never> | undefined;
  const [strategy, setStrategy] = useState<StrategyRef>(init?.strategy ?? (meta.strategies[0] ? { strategy_id: meta.strategies[0].id } : { baseline: "piotroski" }));
  const [periods, setPeriods] = useState<PeriodIn[]>(init?.periods ?? [{ start: "2023-04-01", end: "2024-04-01" }]);
  const [selection, setSelection] = useState<SelectionValue>(init?.selection ?? DEFAULT_SELECTION);
  const [pf, setPf] = useState<PortfolioValue>(() => pickPortfolio(init));
  const [fy, setFy] = useState<{ fy_start: number | null; fy_end: number | null }>({ fy_start: init?.fy_start ?? null, fy_end: init?.fy_end ?? null });
  const [population, setPopulation] = useState<string>(init?.population ?? "hard_pass");
  const [batch, setBatch] = useState({ from: 2020, to: 2024, md: "04-01", months: 12 });
  const [name, setName] = useState("");
  const [expId, setExpId] = useState<number | null>(null);
  const job = useLabJob();

  const early = meta.earliest_selection_date;
  const bad = periods.find((p) => !p.start || !p.end || p.end <= p.start);
  const tooEarly = early ? periods.find((p) => p.start < early) : undefined;

  async function run() {
    const params = { strategy, periods, selection, ...pf, ...fy, population };
    const id = await job.start("backtest", name, params);
    if (id) { setExpId(id); onOpen?.(id); }
  }
  function generate() {
    const out: PeriodIn[] = [];
    for (let y = batch.from; y <= batch.to && out.length < 24; y++) {
      const s = `${y}-${batch.md}`;
      out.push({ start: s, end: addMonths(s, batch.months) });
    }
    setPeriods(out);
  }

  return (
    <div className="space-y-5">
      <Card title="參數設定" subtitle={`選股只使用當時已公告的財報：${meta.announce_rule}`}>
        <div className="grid gap-4 md:grid-cols-3 lg:grid-cols-4">
          <StrategySelect meta={meta} value={strategy} onChange={setStrategy} />
          <SelectionFields value={selection} onChange={setSelection} piotroski={strategy.baseline === "piotroski"} rank={isMetricKey(strategy.baseline)} />
          <Field label="計算分數與報酬關係的母體">
            <Select value={population} onChange={(e) => setPopulation(e.target.value)}>
              <option value="hard_pass">通過硬性條件的企業</option>
              <option value="all_scored">所有有評分的企業</option>
            </Select>
          </Field>
          <PortfolioFields meta={meta} value={pf} onChange={setPf} />
          <Field label="財報起始年度（可選）">
            <Select value={fy.fy_start ?? ""} onChange={(e) => setFy({ ...fy, fy_start: e.target.value ? Number(e.target.value) : null })}>
              <option value="">不限</option>
              {meta.annual_periods.map((y) => <option key={y} value={y}>FY{y}</option>)}
            </Select>
          </Field>
          <Field label="財報結束年度（可選）" hint="早於選股日可取得的最新年度才有效">
            <Select value={fy.fy_end ?? ""} onChange={(e) => setFy({ ...fy, fy_end: e.target.value ? Number(e.target.value) : null })}>
              <option value="">選股日當時最新</option>
              {meta.annual_periods.map((y) => <option key={y} value={y}>FY{y}</option>)}
            </Select>
          </Field>
        </div>

        <div className="mt-5 border-t border-line pt-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="text-[13px] font-medium text-ink-2">選股日與觀察期間（最多 24 期，每期獨立計算）</div>
            <div className="text-xs text-ink-3">股價資料 {meta.price_range ? `${meta.price_range[0]} – ${meta.price_range[1]}` : "無"}・最早可選股日 {early ?? "—"}</div>
          </div>
          <div className="space-y-2">
            {periods.map((p, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2">
                <span className="w-10 text-xs text-ink-3">第 {i + 1} 期</span>
                <Input type="date" value={p.start} onChange={(e) => setPeriods(periods.map((x, k) => k === i ? { ...x, start: e.target.value } : x))} aria-label="選股日" />
                <span className="text-ink-3">→</span>
                <Input type="date" value={p.end} onChange={(e) => setPeriods(periods.map((x, k) => k === i ? { ...x, end: e.target.value } : x))} aria-label="觀察期結束" />
                {periods.length > 1 && <Button size="sm" variant="ghost" onClick={() => setPeriods(periods.filter((_, k) => k !== i))} aria-label="刪除"><Trash2 className="h-3.5 w-3.5" /></Button>}
              </div>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap items-end gap-2 text-[13px]">
            <Button size="sm" variant="ghost" onClick={() => setPeriods([...periods, { start: periods.at(-1)?.end ?? "2024-04-01", end: addMonths(periods.at(-1)?.end ?? "2024-04-01", 12) }])} disabled={periods.length >= 24}>
              <Plus className="h-3.5 w-3.5" />新增一期
            </Button>
            <span className="ml-3 text-xs text-ink-3">批次產生：</span>
            <Input type="number" className="w-20" value={batch.from} onChange={(e) => setBatch({ ...batch, from: Number(e.target.value) })} aria-label="起始年" />
            <span className="text-ink-3">至</span>
            <Input type="number" className="w-20" value={batch.to} onChange={(e) => setBatch({ ...batch, to: Number(e.target.value) })} aria-label="結束年" />
            <span className="text-xs text-ink-3">每年</span>
            <Input className="w-20" value={batch.md} onChange={(e) => setBatch({ ...batch, md: e.target.value })} aria-label="月-日" />
            <span className="text-xs text-ink-3">持有</span>
            <Input type="number" className="w-16" value={batch.months} onChange={(e) => setBatch({ ...batch, months: Number(e.target.value) })} aria-label="持有月數" />
            <span className="text-xs text-ink-3">個月</span>
            <Button size="sm" onClick={generate}>產生</Button>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="實驗名稱（可留白）" className="w-64" />
          <Button variant="primary" onClick={run} loading={job.running} disabled={!!bad || job.running || incompleteMetricKey(strategy.baseline)}>執行驗證</Button>
          {bad && <span className="text-xs text-bad-ink">期間設定有誤：結束日必須晚於選股日</span>}
          {tooEarly && <span className="text-xs text-warn-ink">{tooEarly.start} 早於最早可選股日，該期會回報「尚無可取得的年報」</span>}
        </div>
        <div className="mt-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
      </Card>
      {expId && <ExperimentLoader id={expId} />}
    </div>
  );
}

function ExperimentLoader({ id }: { id: number }) {
  const { data, error } = useApi<Experiment<BacktestResultData>>(`/api/lab/experiments/${id}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入結果…" />;
  return <BacktestResult exp={data} />;
}

// ---------------------------------------------------------------- result
export function BacktestResult({ exp }: { exp: Experiment<BacktestResultData> }) {
  const r = exp.result;
  const [pi, setPi] = useState(0);
  const p = r.periods[pi];
  return (
    <div className="space-y-5">
      <ResultHeader exp={exp} />
      {r.periods.length > 1 && <BatchOverview r={r} onPick={setPi} />}
      {r.periods.length > 1 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-ink-3">查看單期細節</span>
          <Select value={pi} onChange={(e) => setPi(Number(e.target.value))}>
            {r.periods.map((x, i) => <option key={i} value={i}>{x.period.start} → {x.period.end}{x.ok ? "" : "（無法計算）"}</option>)}
          </Select>
        </div>
      )}
      {p && (p.ok ? <PeriodDetail p={p} source={exp.meta.data_source_label} /> : <ErrorBox>{p.period.start} → {p.period.end}：{p.error}</ErrorBox>)}
      <Definitions keys={["total_return", "annualized", "mdd", "volatility", "sharpe", "spearman", "kruskal", "mannwhitney"]} />
      <MethodNotes meta={exp.meta} />
    </div>
  );
}

function BatchOverview({ r, onPick }: { r: BacktestResultData; onPick: (i: number) => void }) {
  const ok = r.summary.filter((s) => !s.error);
  const hasBench = ok.some((s) => s.benchmark_return_pct !== null && s.benchmark_return_pct !== undefined);
  const series = [{ key: "ret", label: "策略組合" }, ...(hasBench ? [{ key: "bm", label: "大盤總報酬" }] : [])];
  const legend = useSeriesLegend(series.map((s) => s.label));
  const rows = r.summary.map((s) => ({ name: s.start, ret: s.total_return_pct ?? null, bm: s.benchmark_return_pct ?? null }));
  const a = r.aggregate;
  return (
    <>
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="可計算期數" value={`${a.periods_ok} / ${r.summary.length}`} />
        <Stat label="各期總報酬 平均" value={pct(a.total_return.mean)} sub={`中位數 ${pct(a.total_return.median)}・標準差 ${num(a.total_return.std)}`} />
        <Stat label="超額報酬（相對大盤）平均" value={a.excess_vs_benchmark.n ? pct(a.excess_vs_benchmark.mean) : "無法計算"} sub={a.excess_vs_benchmark.n ? `${a.excess_vs_benchmark.n} 期` : "大盤指數無法取得"} />
        <Stat label="分數與報酬 Spearman 平均" value={num(a.spearman_return.mean, 3)} sub={`${a.spearman_return.n} 期・各期範圍 ${num(a.spearman_return.min, 2)} ~ ${num(a.spearman_return.max, 2)}`} />
      </div>
      <ChartFrame title="各期總報酬" unit="%" period={`${r.summary[0]?.start} – ${r.summary.at(-1)?.end}`} legend={legend}>
        <Bars rows={rows} x="name" series={series} yFmt={(v) => `${v.toFixed(0)}%`} />
      </ChartFrame>
      <DataTable rows={r.summary} rowKey={(s) => s.start + s.end} onRow={(s) => onPick(r.summary.indexOf(s))} cols={[
        { key: "start", label: "選股日", value: (s) => s.start },
        { key: "end", label: "結束日", value: (s) => s.end },
        { key: "fy", label: "使用年報", render: (s) => s.base_fy ? `FY${s.base_fy}` : "—" },
        { key: "sel", label: "入選／投入", align: "right", value: (s) => s.selected ?? null, render: (s) => s.error ? <span className="text-bad-ink">{s.error}</span> : `${s.selected} / ${s.invested}` },
        { key: "ret", label: "總報酬", align: "right", value: (s) => s.total_return_pct, render: (s) => pct(s.total_return_pct) },
        { key: "ann", label: "年化", align: "right", value: (s) => s.annualized_pct, render: (s) => pct(s.annualized_pct) },
        { key: "mdd", label: "最大回撤", align: "right", value: (s) => s.max_drawdown_pct, render: (s) => pct(s.max_drawdown_pct) },
        { key: "vol", label: "波動率", align: "right", value: (s) => s.volatility_pct, render: (s) => pct(s.volatility_pct).replace("+", "") },
        { key: "sh", label: "Sharpe", align: "right", value: (s) => s.sharpe, render: (s) => num(s.sharpe) },
        { key: "bm", label: "大盤", align: "right", value: (s) => s.benchmark_return_pct, render: (s) => pct(s.benchmark_return_pct) },
        { key: "rho", label: "Spearman（p）", align: "right", value: (s) => s.spearman_return, render: (s) => `${num(s.spearman_return, 3)}（${pval(s.spearman_p)}）` },
      ]} />
    </>
  );
}

function PeriodDetail({ p, source }: { p: PeriodResult; source: string }) {
  const open = useCompanyDrawer();
  const [view, setView] = useState<"return" | "roe">("return");
  const pf = p.portfolio, bm = p.benchmark, pop = p.population;
  const period = `${p.period.start} – ${p.period.end}`;
  const navSeries = [{ key: "pf", label: "策略組合" }, ...(bm.available && bm.nav ? [{ key: "bm", label: "大盤總報酬" }] : [])];
  const legend = useSeriesLegend(navSeries.map((s) => s.label));
  const bmMap = new Map((bm.nav ?? []).map((x) => [x.date, x.cum_return_pct]));
  const navRows = pf.nav.map((x) => ({ date: x.date, pf: x.cum_return_pct, bm: bmMap.get(x.date) ?? null }));
  const nextFy = pop?.next_fiscal_year;
  const mr = p.metric_rank;
  const xName = mr ? `${mr.metric_name}（原始值）` : "規則分數";
  return (
    <div className="space-y-5">
      <div className="rounded-lg bg-well px-4 py-2.5 text-[13px] text-ink-2">
        選股日 {p.pit.as_of} 可取得的最新年報為 <b className="font-medium text-ink">FY{p.pit.latest_annual}</b>（公告期限 {p.pit.latest_annual_available_on}）・
        {p.selection_rule}・母體 {p.universe_size.toLocaleString()} 家：完全符合 {p.classification_counts.full ?? 0}、部分符合 {p.classification_counts.partial ?? 0}、
        資料不足 {p.classification_counts.insufficient ?? 0}、不符合 {p.classification_counts.fail ?? 0}
      </div>
      <CompletenessNote c={p.completeness} asOf={p.pit.as_of} />
      {mr && <MetricRankNote m={mr} asOf={p.pit.as_of} />}
      {p.cutoff_ties && p.cutoff_ties.tied > 1 && (
        <div className="rounded-lg bg-well px-4 py-2.5 text-[13px] text-ink-2">
          第 {p.selected_count} 名的值 <TieNote t={p.cutoff_ties} />；同分排序規則：{p.cutoff_ties.rule}。{p.cutoff_ties.note}
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="入選／實際投入" value={`${p.selected_count} / ${pf.invested_count}`} sub={pf.excluded_count ? `${pf.excluded_count} 家無股價未投入` : "全部投入"} />
        <Stat label="總報酬" value={pct(pf.total_return_pct)} sub={`${pf.days} 天`} />
        <Stat label="年化報酬" value={pct(pf.annualized_pct)} sub={pf.short_period ? "持有不足 1 年，僅供參考" : undefined} />
        <Stat label="最大回撤" value={pct(pf.max_drawdown_pct)} />
        <Stat label="波動率／Sharpe" value={`${num(pf.volatility_pct, 1)}%`} sub={`Sharpe ${num(pf.sharpe)}`} />
        <Stat label="大盤總報酬" value={bm.available ? pct(bm.total_return_pct) : "無法取得"} sub={bm.available ? bm.label : bm.reason} />
      </div>
      {p.selected_count === 0 && <ErrorBox>此期間沒有企業符合入選條件，因此不計算投資組合；不會以其他企業補入。</ErrorBox>}

      {pf.nav.length > 1 && (
        <ChartFrame title="累積報酬（含股利）" unit="%" period={period} source={source} legend={legend}
          subtitle={!bm.available ? `大盤基準無法取得：${bm.reason}` : undefined}>
          <Lines rows={navRows} x="date" series={navSeries} yFmt={(v) => `${v.toFixed(0)}%`} xFmt={(d) => String(d).slice(0, 7)} zero />
        </ChartFrame>
      )}

      {pop && pop.n > 0 && (
        <>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
            <TestCard title="分數 vs 報酬（Spearman）" t={pop.spearman_return} />
            <TestCard title={`分數 vs 隔年 ROE（FY${nextFy ?? "—"}）`} t={pop.spearman_roe_next} />
            <TestCard title="高／中／低分組報酬（Kruskal–Wallis）" t={pop.kruskal_return} />
            <TestCard title="高分組 vs 低分組（Mann–Whitney）" t={pop.high_vs_low_return} />
          </div>
          <div className="flex items-center gap-2">
            <Tabs small value={view} onChange={setView} items={[{ value: "return", label: "後續股價報酬" }, { value: "roe", label: `隔年 ROE` }]} />
            <span className="text-xs text-ink-3">母體：{pop.definition}（{pop.n} 家；點擊圓點可看原始財報）</span>
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <ChartFrame title={`${mr ? mr.metric_name : "規則分數"}與${view === "return" ? "後續報酬" : "隔年 ROE"}`} unit="%" period={period} source={source}>
              <ScoreScatter xLabel={xName} yLabel={view === "return" ? "報酬" : "隔年 ROE"} yFmt={(v) => `${v.toFixed(0)}%`}
                onPick={(c) => open(c, p.period.start)}
                points={pop.scatter.flatMap((s) => {
                  const y = view === "return" ? s.return_pct : s.roe_next;
                  const x = mr ? s.metric_value : s.score;
                  return y === null || x === null || x === undefined ? [] : [{ code: s.code, name: s.name, x, y }];
                })} />
            </ChartFrame>
            <ChartFrame title={`各${mr ? "排名百分位" : "分數"}區間的${view === "return" ? "報酬" : "隔年 ROE"}中位數`} unit="%" period={period} source={source}>
              <SimpleBars label="中位數" yFmt={(v) => `${v.toFixed(1)}%`}
                rows={pop.bins.map((b) => ({ name: `${b.range[0]}–${b.range[1]}`, n: b.n, value: (view === "return" ? b.return : b.roe_next).median }))} />
            </ChartFrame>
          </div>
          <DataTable rows={pop.groups} rowKey={(g) => g.group} cols={[
            { key: "g", label: mr ? `分組（依 ${mr.metric_name} 排名三等分）` : "分組（依分數排名三等分）", render: (g) => mr ? g.label.replace("分組", "排名組") : g.label },
            { key: "n", label: "企業數", align: "right", value: (g) => g.n },
            { key: "r", label: mr ? `${mr.metric_name} 範圍` : "分數範圍", align: "right", render: (g) => mr
              ? (g.value_range ? `${fmtMetric(g.value_range[0], mr.unit)} – ${fmtMetric(g.value_range[1], mr.unit)}` : "—")
              : (g.score_range ? `${g.score_range[0].toFixed(1)} – ${g.score_range[1].toFixed(1)}` : "—") },
            { key: "rm", label: "報酬 平均", align: "right", render: (g) => pct(g.return.mean) },
            { key: "rd", label: "報酬 中位數", align: "right", render: (g) => pct(g.return.median) },
            { key: "rs", label: "報酬 標準差", align: "right", render: (g) => num(g.return.std, 1) },
            { key: "em", label: "隔年 ROE 中位數", align: "right", render: (g) => pct(g.roe_next.median).replace("+", "") },
          ]} />
        </>
      )}

      <Card title={`入選企業的後續財務表現（以 FY${p.followup.base_year} 為基準）`} subtitle="各年度中位數（括號為有資料的企業數）。尚未公告的年度不顯示。">
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead><tr><th className="py-2 text-left text-xs font-medium text-ink-3">指標</th>
              {[p.followup.base_year, ...p.followup.years].map((y) => <th key={y} className="py-2 text-right text-xs font-medium text-ink-3">FY{y}</th>)}</tr></thead>
            <tbody>
              {Object.keys(FOLLOW_LABEL).map((k) => (
                <tr key={k} className="border-t border-line">
                  <td className="py-2 text-ink-2">{FOLLOW_LABEL[k]}</td>
                  {[p.followup.base_year, ...p.followup.years].map((y) => {
                    const s = p.followup.summary[y]?.[k] as St | undefined;
                    return <td key={y} className="tabular py-2 text-right">{fmtFollow(k, s?.median)} <span className="text-xs text-ink-3">({s?.n ?? 0})</span></td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          {p.followup.note && <p className="mt-2 text-xs text-ink-3">{p.followup.note}</p>}
        </div>
      </Card>

      <Card title="入選企業明細" subtitle="點擊列可查看當時可取得的原始財報。報酬為個股持有期間（含股利、扣費用）。">
        <DataTable rows={p.selected} rowKey={(s) => s.code} onRow={(s) => open(s.code, p.period.start)}
          search={(s) => `${s.code} ${s.name} ${s.industry}`} initialSort={{ key: "rank", dir: "asc" }} cols={[
            { key: "rank", label: "當時排名", align: "right", value: (s) => s.rank },
            { key: "co", label: "企業", value: (s) => s.code, render: (s) => <CompanyLink code={s.code} name={s.name} asOf={p.period.start} /> },
            { key: "ind", label: "產業", value: (s) => s.industry },
            mr
              ? { key: "score", label: `${mr.metric_name}（FY${mr.period}）`, align: "right", value: (s) => s.metric_value, render: (s) => fmtMetric(s.metric_value, mr.unit) }
              : { key: "score", label: s0(p) ? "F-Score" : "分數", align: "right", value: (s) => s.f_score ?? s.score, render: (s) => s.f_score !== null ? `${s.f_score}/9` : num(s.score, 1) },
            { key: "ret", label: "報酬", align: "right", value: (s) => s.position?.return_pct, render: (s) => s.position?.excluded ? <Badge tone="warn">{s.position.excluded}</Badge> : pct(s.position?.return_pct) },
            { key: "in", label: "買進", align: "right", render: (s) => s.position?.entry_price ? `${s.position.entry_date} @${s.position.entry_price}` : "—" },
            { key: "out", label: "賣出", align: "right", render: (s) => s.position?.exit_price ? `${s.position.exit_date} @${s.position.exit_price}` : "—" },
            { key: "div", label: "現金股利", align: "right", value: (s) => s.position?.cash_dividends, render: (s) => s.position?.cash_dividends ? Math.round(s.position.cash_dividends).toLocaleString() : "—" },
            { key: "roe", label: "ROE（當時）", align: "right", value: (s) => s.metrics.roe, render: (s) => pct(s.metrics.roe).replace("+", "") },
            { key: "flags", label: "注意", render: (s) => s.position?.flags.length ? <span title={s.position.flags.join("\n")}><Badge tone="warn">{s.position.flags.length} 項</Badge></span> : "" },
          ]} />
      </Card>

      {pop && (pop.flagged.length > 0 || pop.excluded.length > 0) && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card title={`股本變動或資料缺口（${pop.flagged.length}）`} subtitle="未還原的除權、減資、現增或停牌會影響報酬，請個別確認。">
            <ul className="max-h-64 space-y-1.5 overflow-y-auto text-[13px]">
              {pop.flagged.map((f) => <li key={f.code}><CompanyLink code={f.code} name={f.name} asOf={p.period.start} /><span className="ml-2 text-ink-3">{f.flags.join("；")}</span></li>)}
            </ul>
          </Card>
          <Card title={`未納入統計（${pop.excluded.length}）`} subtitle="沒有分數或沒有股價的企業不列入相關係數計算。">
            <ul className="max-h-64 space-y-1.5 overflow-y-auto text-[13px]">
              {pop.excluded.map((f) => <li key={f.code}><CompanyLink code={f.code} name={f.name} /><span className="ml-2 text-ink-3">{f.reason}</span></li>)}
            </ul>
          </Card>
        </div>
      )}
    </div>
  );
}

const s0 = (p: PeriodResult) => p.selected.length > 0 && p.selected[0].f_score !== null;

function TestCard({ title, t }: { title: string; t: Test }) {
  const v = t.rho !== undefined ? t.rho : t.statistic;
  const n = Array.isArray(t.n) ? t.n.join(" vs ") : t.n;
  return (
    <div className="pane px-4 py-3">
      <div className="text-xs font-medium text-ink-3">{title}</div>
      <div className="mt-1.5 text-[22px] tabular">{v === null || v === undefined ? "—" : t.rho !== undefined ? `ρ = ${v.toFixed(3)}` : `${t.test.startsWith("Kruskal") ? "H" : "U"} = ${v.toFixed(1)}`}</div>
      <div className="mt-1 text-xs text-ink-3">p {t.p_value !== null && t.p_value < 0.001 ? "" : "= "}{pval(t.p_value)}{n !== undefined && `・n = ${n}`}</div>
      <div className="mt-0.5 text-[11px] text-ink-3">{t.test}</div>
    </div>
  );
}

