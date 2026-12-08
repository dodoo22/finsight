"use client";

// 資料品質: coverage, missing rates and reasons, completeness, anomalies, companies without prices,
// plus the missing-data handling experiment (artificial missingness; original data never modified).

import { AlertTriangle } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, Stat } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { num, parseList, ratio, useLabJob, type Experiment, type LabMeta, type Stat as St, type StrategyRef } from "@/lib/lab";
import { Bars, Lines, SimpleBars, useSeriesLegend } from "./charts";
import { ChartFrame, CompanyLink, DataTable, DEFAULT_PORTFOLIO, JobBar, MethodNotes, PortfolioFields, ResultHeader, StrategySelect, type PortfolioValue } from "./common";

interface Quality {
  source: string; source_label: string; last_sync: { finished_at: string | null; status: string; message: string } | null; sync_count: number;
  company_count: number; industries: { industry: string; count: number }[];
  periods: { annual: [string, string] | null; quarterly: [string, string] | null; window_years: string[] };
  metrics: { metric: string; name: string; missing_rate: number; latest_missing_rate: number; reasons: Record<string, number> }[];
  completeness: { histogram: { range: [number, number]; n: number }[]; lowest: { code: string; name: string; industry: string; completeness: number; has_prices: boolean }[]; mean: St };
  anomalies: { code: string; name: string; metric: string; name_metric: string; value: number; median: number; robust_z: number }[];
  anomaly_rule: string; invalid: { metric: string; name: string; count: number }[];
  without_prices: { code: string; name: string }[]; without_prices_count: number; limitations: string[];
}
const REASON: Record<string, string> = {
  missing_input: "原始欄位缺漏", invalid_denominator: "分母 ≤ 0 或為 0", insufficient_history: "歷史期數不足", not_reported: "該期未申報", unsupported: "不支援此頻率", unknown: "其他",
};

interface MissingData {
  population: number; with_missing: number; complete: number; methods: Record<string, string>;
  comparison: { method: string; label: string; spearman_vs_available: number | null; top_overlap: number | null }[];
  companies: ({ code: string; name: string; missing: number } & Record<string, number | null | string>)[];
  artificial: { rates: number[]; repetitions: number; seed: number; note: string;
    results: { rate: number; methods: Record<string, { spearman: number | null; top_overlap: number | null; mae_score: number | null }>; interval_width: number | null }[] };
}

export function QualityTab({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  const { data: q, error } = useApi<Quality>("/api/lab/quality");
  return (
    <div className="space-y-5">
      {error && <ErrorBox>{error}</ErrorBox>}
      {!q && !error && <Loading label="計算資料品質報告…" />}
      {q && <QualityReport q={q} />}
      <MissingExperiment meta={meta} initial={initial} onOpen={onOpen} />
    </div>
  );
}

function QualityReport({ q }: { q: Quality }) {
  const top = [...q.metrics].sort((a, b) => b.latest_missing_rate - a.latest_missing_rate);
  return (
    <>
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="資料來源" value={<span className="text-[20px]">{q.source_label}</span>}
          sub={q.last_sync ? <span className="line-clamp-2" title={q.last_sync.message}>最近更新 {q.last_sync.finished_at ? new Date(q.last_sync.finished_at).toLocaleString("zh-TW") : "—"}・{q.last_sync.message}</span> : "尚未匯入"} />
        <Stat label="企業數" value={q.company_count} sub={`${q.industries.length} 個產業`} />
        <Stat label="期間涵蓋" value={<span className="text-[20px]">{q.periods.annual ? `FY${q.periods.annual[0]}–${q.periods.annual[1]}` : "—"}</span>}
          sub={q.periods.quarterly ? `季報 ${q.periods.quarterly[0]}–${q.periods.quarterly[1]}` : undefined} />
        <Stat label="企業資料完整度（平均）" value={ratio(q.completeness.mean.mean, 1)} sub={`中位數 ${ratio(q.completeness.mean.median, 0)}・${q.without_prices_count} 家無股價`} />
      </div>
      <div className="flex items-start gap-2 rounded-lg bg-warn-soft px-4 py-2.5 text-[13px] text-warn-ink">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <ul className="space-y-0.5">{q.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <ChartFrame title="企業資料完整度分布" unit="家" period={`近 ${q.periods.window_years.length} 年（${q.periods.window_years.join("、")}）`} source={q.source_label}
          subtitle="完整度 = 有值的指標數 ÷ 應有指標數"
          headline={(() => {
            const top = q.completeness.histogram[q.completeness.histogram.length - 1];
            return top && q.company_count ? { value: `${((top.n / q.company_count) * 100).toFixed(0)}%`, caption: `${top.n.toLocaleString()} 家企業完整度 ≥ ${Math.round(top.range[0] * 100)}%` } : undefined;
          })()}>
          <SimpleBars label="企業數" yFmt={(v) => v.toFixed(0)} rows={q.completeness.histogram.map((h) => ({ name: `${Math.round(h.range[0] * 100)}–${Math.round(h.range[1] * 100)}%`, value: h.n }))} />
        </ChartFrame>
        <ChartFrame title="缺失率最高的指標（最新年度）" unit="%" source={q.source_label}
          headline={top[0] ? { value: `${(top[0].latest_missing_rate * 100).toFixed(0)}%`, caption: `${top[0].name} 缺失率最高（缺失不代表表現差）` } : undefined}>
          <Bars horizontal rows={top.slice(0, 10).map((m) => ({ name: m.name, rate: m.latest_missing_rate * 100 }))} x="name"
            series={[{ key: "rate", label: "缺失率" }]} yFmt={(v) => `${v.toFixed(0)}%`} height={300} />
        </ChartFrame>
      </div>

      <Card title="各指標缺失率與原因" subtitle="缺失不代表表現差；原因由計算程式記錄。">
        <DataTable rows={q.metrics} rowKey={(m) => m.metric} search={(m) => `${m.metric} ${m.name}`} initialSort={{ key: "latest", dir: "desc" }} cols={[
          { key: "name", label: "指標", value: (m) => m.name },
          { key: "all", label: "缺失率（全部期間）", align: "right", value: (m) => m.missing_rate, render: (m) => ratio(m.missing_rate) },
          { key: "latest", label: "缺失率（最新年度）", align: "right", value: (m) => m.latest_missing_rate, render: (m) => ratio(m.latest_missing_rate) },
          { key: "r", label: "原因（次數）", render: (m) => <span className="text-xs text-ink-2">{Object.entries(m.reasons).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${REASON[k] ?? k} ${n}`).join("・") || "—"}</span> },
        ]} />
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="資料最不完整的企業" subtitle="點擊可查看原始財報">
          <DataTable rows={q.completeness.lowest} rowKey={(c) => c.code} pageSize={12} cols={[
            { key: "co", label: "企業", value: (c) => c.code, render: (c) => <CompanyLink code={c.code} name={c.name} /> },
            { key: "ind", label: "產業", value: (c) => c.industry },
            { key: "c", label: "完整度", align: "right", value: (c) => c.completeness, render: (c) => ratio(c.completeness, 0) },
            { key: "p", label: "股價", render: (c) => c.has_prices ? "有" : <Badge tone="warn">無</Badge> },
          ]} />
        </Card>
        <Card title={`可能異常的數值（${q.anomalies.length}）`} subtitle={q.anomaly_rule}>
          <DataTable rows={q.anomalies} rowKey={(a) => a.code + a.metric} pageSize={12} initialSort={{ key: "z", dir: "desc" }} cols={[
            { key: "co", label: "企業", value: (a) => a.code, render: (a) => <CompanyLink code={a.code} name={a.name} /> },
            { key: "m", label: "指標", value: (a) => a.name_metric },
            { key: "v", label: "數值", align: "right", value: (a) => a.value, render: (a) => Math.abs(a.value) >= 1e6 ? a.value.toExponential(2) : num(a.value) },
            { key: "md", label: "全體中位數", align: "right", render: (a) => num(a.median) },
            { key: "z", label: "穩健 z", align: "right", value: (a) => Math.abs(a.robust_z), render: (a) => Math.abs(a.robust_z) >= 1e4 ? a.robust_z.toExponential(1) : num(a.robust_z, 1) },
          ]} />
        </Card>
      </div>

      {(q.invalid.length > 0 || q.without_prices.length > 0) && (
        <div className="grid gap-5 xl:grid-cols-2">
          <Card title="無法計算的指標（數值無效）">
            {q.invalid.length ? <ul className="text-[13px]">{q.invalid.map((i) => <li key={i.metric}>{i.name}：{i.count} 筆</li>)}</ul> : <div className="text-[13px] text-ink-3">無</div>}
          </Card>
          <Card title={`沒有股價、無法計算報酬的企業（${q.without_prices_count}）`} subtitle="回測時會排除並列出原因">
            <div className="flex flex-wrap gap-x-3 gap-y-1 text-[13px]">{q.without_prices.map((c) => <CompanyLink key={c.code} code={c.code} name={c.name} />)}</div>
          </Card>
        </div>
      )}
    </>
  );
}

function MissingExperiment({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  const init = initial as Record<string, never> | undefined;
  const c0 = (init?.config ?? {}) as Record<string, never>;
  const [strategy, setStrategy] = useState<StrategyRef>(init?.strategy ?? { strategy_id: meta.strategies[0]?.id });
  const [asOf, setAsOf] = useState<string>(init?.as_of ?? "");
  const [uni, setUni] = useState<PortfolioValue>({ ...DEFAULT_PORTFOLIO, industries: init?.industries ?? [], markets: init?.markets ?? [] });
  const [rates, setRates] = useState<string>(((c0.rates as number[] | undefined) ?? [0.1, 0.2, 0.3]).map((r) => r * 100).join(", "));
  const [reps, setReps] = useState<number>(c0.repetitions ?? 20);
  const [seed, setSeed] = useState<number>(c0.seed ?? 7);
  const [topN, setTopN] = useState<number>(c0.top_n ?? 10);
  const [name, setName] = useState("");
  const [expId, setExpId] = useState<number | null>(null);
  const job = useLabJob();
  async function run() {
    const config = { rates: parseList(rates).map((r) => r / 100).filter((r) => r > 0 && r < 1), repetitions: reps, seed, top_n: topN };
    const id = await job.start("missing", name, { strategy, as_of: asOf || null, industries: uni.industries, markets: uni.markets, config });
    if (id) { setExpId(id); onOpen?.(id); }
  }
  return (
    <>
      <Card title="缺失資料處理方式實驗" subtitle="比較不同的缺值處理對評分與排名的影響；人為缺失只在記憶體中模擬，不會修改原始資料。">
        <div className="grid gap-4 md:grid-cols-3 lg:grid-cols-4">
          <StrategySelect meta={meta} value={strategy} onChange={setStrategy} allowBaseline={false} />
          <Field label="評估日（可選）"><Input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></Field>
          <PortfolioFields meta={meta} value={uni} onChange={setUni} universeOnly />
          <Field label="人為缺失比例（%，逗號分隔）"><Input value={rates} onChange={(e) => setRates(e.target.value)} /></Field>
          <Field label="每個比例重複次數"><Input type="number" min={1} max={200} value={reps} onChange={(e) => setReps(Number(e.target.value))} /></Field>
          <Field label="隨機種子"><Input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></Field>
          <Field label="比較前 N 名"><Input type="number" min={1} max={200} value={topN} onChange={(e) => setTopN(Number(e.target.value))} /></Field>
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="實驗名稱（可留白）" className="w-64" />
          <Button variant="primary" onClick={run} loading={job.running} disabled={!strategy.strategy_id || job.running}>執行實驗</Button>
        </div>
        <div className="mt-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
      </Card>
      {expId && <MissingLoader id={expId} />}
    </>
  );
}

function MissingLoader({ id }: { id: number }) {
  const { data, error } = useApi<Experiment<MissingData>>(`/api/lab/experiments/${id}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入結果…" />;
  return <MissingResult exp={data} />;
}

const M_ORDER = ["zero", "available", "coverage", "interval_low", "interval_high"];

export function MissingResult({ exp }: { exp: Experiment<MissingData> }) {
  const r = exp.result;
  const artMethods = Object.keys(r.artificial.results[0]?.methods ?? {});
  const short = (m: string) => r.methods[m]?.split("（")[0] ?? m;
  const legend = useSeriesLegend(artMethods.map(short));
  const rows = r.artificial.results.map((x) => ({ rate: x.rate * 100, ...Object.fromEntries(artMethods.map((m) => [m, x.methods[m]?.spearman ?? null])) }));
  const ovRows = r.artificial.results.map((x) => ({ rate: x.rate * 100, ...Object.fromEntries(artMethods.map((m) => [m, x.methods[m]?.top_overlap === null || x.methods[m]?.top_overlap === undefined ? null : x.methods[m].top_overlap! * 100])) }));
  const src = exp.meta.data_source_label;
  return (
    <div className="space-y-5">
      <ResultHeader exp={exp} />
      <div className="grid gap-3 md:grid-cols-3">
        <Stat label="評分企業" value={r.population} />
        <Stat label="有缺失條件的企業" value={r.with_missing} sub="這些企業的分數會因處理方式而不同" />
        <Stat label="資料完整的企業" value={r.complete} sub="人為缺失實驗只用這些企業" />
      </div>
      <Card title="真實資料：各處理方式與目前做法的差異">
        <DataTable rows={r.comparison} rowKey={(c) => c.method} cols={[
          { key: "m", label: "處理方式", render: (c) => c.label },
          { key: "s", label: "與目前做法的 Spearman", align: "right", render: (c) => num(c.spearman_vs_available, 3) },
          { key: "t", label: "前 N 名重疊", align: "right", render: (c) => ratio(c.top_overlap, 0) },
        ]} />
      </Card>
      {rows.length > 0 && (
        <div className="grid gap-5 xl:grid-cols-2">
          <ChartFrame title="人為缺失比例 vs 排名還原度（Spearman）" unit="ρ（與完整資料的排名相關）" source={src} legend={legend}
            subtitle={`每個比例重複 ${r.artificial.repetitions} 次・種子 ${r.artificial.seed}`}>
            <Lines rows={rows} x="rate" series={artMethods.map((m) => ({ key: m, label: short(m) }))} yFmt={(v) => v.toFixed(2)} xFmt={(v) => `${v}%`} dots />
          </ChartFrame>
          <ChartFrame title="人為缺失比例 vs 前 N 名重疊率" unit="%" source={src} legend={legend}>
            <Lines rows={ovRows} x="rate" series={artMethods.map((m) => ({ key: m, label: short(m) }))} yFmt={(v) => `${v.toFixed(0)}%`} xFmt={(v) => `${v}%`} dots />
          </ChartFrame>
        </div>
      )}
      <p className="text-xs text-ink-3">{r.artificial.note}</p>
      <Card title="各企業在不同處理方式下的分數與排名" subtitle="區間：缺失全視為未達（下限）～全視為達標（上限）">
        <DataTable rows={r.companies} rowKey={(c) => c.code} search={(c) => `${c.code} ${c.name}`} initialSort={{ key: "missing", dir: "desc" }} cols={[
          { key: "co", label: "企業", value: (c) => c.code, render: (c) => <CompanyLink code={c.code} name={c.name} /> },
          { key: "missing", label: "缺失條件數", align: "right", value: (c) => c.missing },
          ...M_ORDER.map((m) => ({ key: m, label: short(m), align: "right" as const, value: (c: MissingData["companies"][number]) => c[m] as number | null,
            render: (c: MissingData["companies"][number]) => `${num(c[m] as number | null, 1)}（#${c[`rank_${m}`] ?? "—"}）` })),
        ]} />
      </Card>
      <MethodNotes meta={exp.meta} />
    </div>
  );
}
