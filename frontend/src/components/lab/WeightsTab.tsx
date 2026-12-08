"use client";

// 權重敏感度分析: how much the RANKING moves when weights / scoring change. Not an investment-risk measure.

import { AlertTriangle, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, Select, Stat } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { num, parseList, ratio, useLabJob, type Experiment, type LabMeta, type Stat as St, type StrategyRef } from "@/lib/lab";
import { allConditions } from "@/lib/rules";
import type { StrategyDefinition } from "@/lib/types";
import { Lines, useSeriesLegend } from "./charts";
import { ChartFrame, CompanyLink, DataTable, Definitions, JobBar, MethodNotes, PortfolioFields, ResultHeader, StrategySelect, DEFAULT_PORTFOLIO, type PortfolioValue } from "./common";

interface McCompany { code: string; name: string; base_rank: number; mean_rank: number; rank_std: number; min_rank: number; max_rank: number; top_n_freq: number }
interface Oat { condition_id: string; label: string; factor: number; top_overlap: number; spearman: number | null; kendall: number | null; entered: string[]; left: string[]; max_rank_shift: number }
interface WeightsData {
  method: string; top_n: number; conditions: { id: string; label: string; weight: number }[]; population: number;
  base_ranking: { code: string; name: string; rank: number; score: number | null }[]; one_at_a_time: Oat[];
  curves: { condition_id: string; label: string; factors: number[]; ranks: Record<string, number[]> }[];
  multi: { name: string; error?: string; weights?: Record<string, number>; top_overlap?: number; spearman?: number | null; kendall?: number | null; entered?: string[]; left?: string[]; max_rank_shift?: number; top?: string[] }[];
  monte_carlo: null | { n: number; seed: number; spread: number; companies: McCompany[]; top_overlap: St; spearman: St; kendall: St; stable: McCompany[]; sensitive: McCompany[]; note: string };
  methods: { rankings: Record<string, string[]>; pairs: { a: string; b: string; top_overlap: number; spearman: number | null; kendall: number | null; max_rank_shift: number }[]; discrete_points: Record<string, number> };
  disclaimer: string;
}
const METHOD: Record<string, string> = { linear: "線性（依達成程度給分）", binary: "二元（符合才給分）", discrete: "離散分級（完全／部分／未達）" };

export function WeightsTab({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  const init = initial as Record<string, never> | undefined;
  const c0 = (init?.config ?? {}) as Record<string, never>;
  const [strategy, setStrategy] = useState<StrategyRef>(init?.strategy ?? { strategy_id: meta.strategies[0]?.id });
  const [asOf, setAsOf] = useState<string>(init?.as_of ?? "");
  const [uni, setUni] = useState<PortfolioValue>({ ...DEFAULT_PORTFOLIO, industries: init?.industries ?? [], markets: init?.markets ?? [] });
  const [method, setMethod] = useState<string>(c0.method ?? "linear");
  const [points, setPoints] = useState<Record<string, number>>(c0.discrete_points ?? { full: 1, partial: 0.5, fail: 0 });
  const [deltas, setDeltas] = useState<string>(((c0.deltas as number[] | undefined) ?? [0.1, 0.2, 0.5]).map((d) => d * 100).join(", "));
  const [topN, setTopN] = useState<number>(c0.top_n ?? 10);
  const [weights, setWeights] = useState<Record<string, number>>(c0.weights ?? {});
  const [scenarios, setScenarios] = useState<{ name: string; weights: Record<string, number> }[]>(c0.scenarios ?? []);
  const [mc, setMc] = useState<{ n: number; seed: number; spread: number }>(c0.monte_carlo ?? { n: 300, seed: 42, spread: 0.5 });
  const [name, setName] = useState("");
  const [expId, setExpId] = useState<number | null>(null);
  const job = useLabJob();
  const { data: sdef } = useApi<{ definition: StrategyDefinition }>(strategy.strategy_id ? `/api/strategies/${strategy.strategy_id}` : null);
  const soft = sdef ? allConditions(sdef.definition.root).filter((c) => c.type === "soft") : [];

  async function run() {
    const config = {
      method, discrete_points: points, deltas: parseList(deltas).map((d) => d / 100), top_n: topN,
      weights: Object.keys(weights).length ? weights : undefined, scenarios, monte_carlo: mc,
    };
    const id = await job.start("weights", name, { strategy, as_of: asOf || null, industries: uni.industries, markets: uni.markets, config });
    if (id) { setExpId(id); onOpen?.(id); }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-start gap-2 rounded-lg bg-warn-soft px-4 py-2.5 text-[13px] text-warn-ink">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        這裡衡量的是「排名穩定度」——企業排序對權重與給分方式有多敏感；它不是投資風險，排名穩定不代表股價波動小或報酬較好。
      </div>
      <Card title="參數設定" subtitle="只調整軟性條件的權重與給分方式；條件判定結果不變。">
        <div className="grid gap-4 md:grid-cols-3 lg:grid-cols-4">
          <StrategySelect meta={meta} value={strategy} onChange={(r) => { setStrategy(r); setWeights({}); setScenarios([]); }} allowBaseline={false} />
          <Field label="評估日（可選）" hint="留白 = 最新財報；填寫則用當時可取得的財報">
            <Input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          </Field>
          <PortfolioFields meta={meta} value={uni} onChange={setUni} universeOnly />
          <Field label="給分方式">
            <Select value={method} onChange={(e) => setMethod(e.target.value)}>
              {Object.entries(METHOD).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          </Field>
          {method === "discrete" && (
            <Field label="離散分級得分（完全／部分／未達）">
              <div className="flex gap-1.5">
                {(["full", "partial", "fail"] as const).map((k) => (
                  <Input key={k} type="number" step={0.1} min={0} max={1} className="w-20" value={points[k]} aria-label={k}
                    onChange={(e) => setPoints({ ...points, [k]: Number(e.target.value) })} />
                ))}
              </div>
            </Field>
          )}
          <Field label="單一權重調整幅度（±%，逗號分隔）"><Input value={deltas} onChange={(e) => setDeltas(e.target.value)} /></Field>
          <Field label="比較前 N 名"><Input type="number" min={1} max={200} value={topN} onChange={(e) => setTopN(Number(e.target.value))} /></Field>
          <Field label="蒙地卡羅次數（0 = 不做）"><Input type="number" min={0} max={5000} value={mc.n} onChange={(e) => setMc({ ...mc, n: Number(e.target.value) })} /></Field>
          <Field label="隨機種子（相同種子可重現）"><Input type="number" value={mc.seed} onChange={(e) => setMc({ ...mc, seed: Number(e.target.value) })} /></Field>
          <Field label="權重擾動範圍（±比例）" hint="0.5 = 每個權重乘上 0.5–1.5 的亂數">
            <Input type="number" step={0.1} min={0.05} max={0.95} value={mc.spread} onChange={(e) => setMc({ ...mc, spread: Number(e.target.value) })} />
          </Field>
        </div>

        <div className="mt-5 border-t border-line pt-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <div className="text-[12px] font-medium text-ink-3">軟性條件權重（手動設定；留白 = 策略原本的權重）</div>
            <Button size="sm" variant="ghost" onClick={() => setScenarios([...scenarios, { name: `情境 ${scenarios.length + 1}`, weights: Object.fromEntries(soft.map((c) => [c.id, c.weight ?? 1])) }])} disabled={!soft.length}>
              <Plus className="h-3.5 w-3.5" />新增多權重情境
            </Button>
          </div>
          {!soft.length && <div className="text-[13px] text-ink-3">{sdef ? "這個策略沒有軟性條件，無法做權重分析。" : "載入條件中…"}</div>}
          {soft.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead><tr>
                  <th className="py-1.5 text-left text-xs font-medium text-ink-3">條件</th>
                  <th className="py-1.5 text-right text-xs font-medium text-ink-3">原權重</th>
                  <th className="py-1.5 text-right text-xs font-medium text-ink-3">基準權重</th>
                  {scenarios.map((s, k) => (
                    <th key={k} className="py-1.5 text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Input className="h-7 w-28 text-xs" value={s.name} onChange={(e) => setScenarios(scenarios.map((x, i) => i === k ? { ...x, name: e.target.value } : x))} />
                        <Button size="sm" variant="ghost" onClick={() => setScenarios(scenarios.filter((_, i) => i !== k))} aria-label="刪除情境"><Trash2 className="h-3.5 w-3.5" /></Button>
                      </div>
                    </th>
                  ))}
                </tr></thead>
                <tbody>
                  {soft.map((c) => (
                    <tr key={c.id} className="border-t border-line">
                      <td className="max-w-[280px] truncate py-1.5" title={c.label ?? c.id}>{c.label ?? c.id}</td>
                      <td className="tabular py-1.5 text-right text-ink-3">{c.weight ?? 1}</td>
                      <td className="py-1.5 text-right">
                        <Input type="number" min={0} step={0.5} className="h-7 w-20 text-xs" value={weights[c.id] ?? ""} placeholder={String(c.weight ?? 1)}
                          onChange={(e) => { const w = { ...weights }; if (e.target.value === "") delete w[c.id]; else w[c.id] = Number(e.target.value); setWeights(w); }} />
                      </td>
                      {scenarios.map((s, k) => (
                        <td key={k} className="py-1.5 text-right">
                          <Input type="number" min={0} step={0.5} className="h-7 w-20 text-xs" value={s.weights[c.id] ?? 0}
                            onChange={(e) => setScenarios(scenarios.map((x, i) => i === k ? { ...x, weights: { ...x.weights, [c.id]: Number(e.target.value) } } : x))} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="實驗名稱（可留白）" className="w-64" />
          <Button variant="primary" onClick={run} loading={job.running} disabled={!soft.length || job.running}>執行分析</Button>
        </div>
        <div className="mt-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
      </Card>
      {expId && <Loader id={expId} />}
    </div>
  );
}

function Loader({ id }: { id: number }) {
  const { data, error } = useApi<Experiment<WeightsData>>(`/api/lab/experiments/${id}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入結果…" />;
  return <WeightsResult exp={data} />;
}

export function WeightsResult({ exp }: { exp: Experiment<WeightsData> }) {
  const r = exp.result;
  const mc = r.monte_carlo;
  const names = Object.fromEntries(r.base_ranking.map((b) => [b.code, b.name]));
  const [cid, setCid] = useState(r.curves[0]?.condition_id ?? "");
  const curve = r.curves.find((c) => c.condition_id === cid);
  const shown = curve ? Object.keys(curve.ranks).slice(0, 6) : [];
  const legend = useSeriesLegend(shown.map((c) => `${c} ${names[c] ?? ""}`));
  const curveRows = curve ? curve.factors.map((f, i) => ({ f, ...Object.fromEntries(shown.map((c) => [c, curve.ranks[c][i]])) })) : [];
  const src = exp.meta.data_source_label;
  const asOf = (exp.params as { as_of?: string | null }).as_of ?? null;
  const period = asOf ? `評估日 ${asOf}` : "最新財報";

  return (
    <div className="space-y-5">
      <ResultHeader exp={exp} />
      <div className="flex items-start gap-2 rounded-lg bg-warn-soft px-4 py-2.5 text-[13px] text-warn-ink"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{r.disclaimer}</div>
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="評分企業數" value={r.population} sub={`給分方式：${METHOD[r.method] ?? r.method}`} />
        <Stat label={`前 ${r.top_n} 名重疊率（模擬平均）`} value={mc ? ratio(mc.top_overlap.mean, 0) : "未執行"} sub={mc ? `最低 ${ratio(mc.top_overlap.min, 0)}・${mc.n} 次` : undefined} />
        <Stat label="Spearman（模擬平均）" value={mc ? num(mc.spearman.mean, 3) : "—"} sub={mc ? `範圍 ${num(mc.spearman.min, 3)} ~ ${num(mc.spearman.max, 3)}` : undefined} />
        <Stat label="Kendall τ（模擬平均）" value={mc ? num(mc.kendall.mean, 3) : "—"} sub={mc ? `隨機種子 ${mc.seed}` : undefined} />
      </div>

      <Card title="單一權重調整" subtitle="一次只改一個條件的權重（其餘不變），與原排名比較。">
        <DataTable rows={r.one_at_a_time} rowKey={(o) => `${o.condition_id}-${o.factor}`} search={(o) => o.label} cols={[
          { key: "l", label: "條件", value: (o) => o.label },
          { key: "f", label: "權重倍數", align: "right", value: (o) => o.factor, render: (o) => `×${o.factor}` },
          { key: "t", label: `前 ${r.top_n} 名重疊`, align: "right", value: (o) => o.top_overlap, render: (o) => ratio(o.top_overlap, 0) },
          { key: "s", label: "Spearman", align: "right", value: (o) => o.spearman, render: (o) => num(o.spearman, 3) },
          { key: "k", label: "Kendall", align: "right", value: (o) => o.kendall, render: (o) => num(o.kendall, 3) },
          { key: "m", label: "最大名次變動", align: "right", value: (o) => o.max_rank_shift },
          { key: "e", label: "進入／離開前 N", render: (o) => <span className="text-xs">{o.entered.map((c) => names[c] ?? c).join("、") || "—"}<span className="text-ink-3"> ／ </span>{o.left.map((c) => names[c] ?? c).join("、") || "—"}</span> },
        ]} />
      </Card>

      {curve && (
        <ChartFrame title="權重倍數 vs 排名（原前 6 名企業）" unit="名次（1 = 最前）" period={period} source={src} legend={legend}
          actions={<Select className="h-8 text-xs" value={cid} onChange={(e) => setCid(e.target.value)}>{r.curves.map((c) => <option key={c.condition_id} value={c.condition_id}>{c.label}</option>)}</Select>}>
          <Lines rows={curveRows} x="f" series={shown.map((c) => ({ key: c, label: `${c} ${names[c] ?? ""}` }))} yFmt={(v) => String(Math.round(v))} xFmt={(v) => `×${v}`} reversed dots />
        </ChartFrame>
      )}

      {r.multi.length > 0 && (
        <Card title="多權重情境">
          <DataTable rows={r.multi} rowKey={(m) => m.name} cols={[
            { key: "n", label: "情境", value: (m) => m.name },
            { key: "t", label: `前 ${r.top_n} 名重疊`, align: "right", render: (m) => m.error ? <span className="text-bad-ink">{m.error}</span> : ratio(m.top_overlap, 0) },
            { key: "s", label: "Spearman", align: "right", render: (m) => num(m.spearman, 3) },
            { key: "k", label: "Kendall", align: "right", render: (m) => num(m.kendall, 3) },
            { key: "x", label: "最大名次變動", align: "right", render: (m) => m.max_rank_shift ?? "—" },
            { key: "top", label: `前 ${r.top_n} 名`, render: (m) => <span className="text-xs">{(m.top ?? []).map((c) => names[c] ?? c).join("、")}</span> },
          ]} />
        </Card>
      )}

      {mc && (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card title={`排名穩定的企業（${mc.stable.length}）`} subtitle={`前 ${r.top_n} 名出現頻率高且排名標準差小`}>
              <CompanyList rows={mc.stable} asOf={asOf} />
            </Card>
            <Card title={`排名敏感的企業（${mc.sensitive.length}）`} subtitle="排名標準差大：名次高度依賴權重設定">
              <CompanyList rows={mc.sensitive} asOf={asOf} />
            </Card>
          </div>
          <Card title="蒙地卡羅模擬：各企業排名分布" subtitle={mc.note}>
            <DataTable rows={mc.companies} rowKey={(c) => c.code} search={(c) => `${c.code} ${c.name}`} initialSort={{ key: "base", dir: "asc" }} cols={[
              { key: "co", label: "企業", value: (c) => c.code, render: (c) => <CompanyLink code={c.code} name={c.name} asOf={asOf} /> },
              { key: "base", label: "原排名", align: "right", value: (c) => c.base_rank },
              { key: "mean", label: "平均排名", align: "right", value: (c) => c.mean_rank, render: (c) => num(c.mean_rank, 1) },
              { key: "std", label: "排名標準差", align: "right", value: (c) => c.rank_std, render: (c) => num(c.rank_std, 1) },
              { key: "range", label: "最佳～最差", align: "right", value: (c) => c.max_rank - c.min_rank, render: (c) => `${c.min_rank} ～ ${c.max_rank}` },
              { key: "freq", label: `前 ${r.top_n} 名頻率`, align: "right", value: (c) => c.top_n_freq, render: (c) => ratio(c.top_n_freq, 0) },
            ]} />
          </Card>
        </>
      )}

      <Card title="給分方式比較" subtitle={`離散分級得分：完全 ${r.methods.discrete_points.full}・部分 ${r.methods.discrete_points.partial}・未達 ${r.methods.discrete_points.fail}`}>
        <div className="grid gap-5 lg:grid-cols-2">
          <DataTable rows={r.methods.pairs} rowKey={(p) => p.a + p.b} cols={[
            { key: "p", label: "比較", render: (p) => `${METHOD[p.a]?.split("（")[0]} vs ${METHOD[p.b]?.split("（")[0]}` },
            { key: "t", label: `前 ${r.top_n} 名重疊`, align: "right", render: (p) => ratio(p.top_overlap, 0) },
            { key: "s", label: "Spearman", align: "right", render: (p) => num(p.spearman, 3) },
            { key: "k", label: "Kendall", align: "right", render: (p) => num(p.kendall, 3) },
            { key: "m", label: "最大名次變動", align: "right", render: (p) => p.max_rank_shift },
          ]} />
          <div className="grid grid-cols-3 gap-3 text-[12.5px]">
            {Object.entries(r.methods.rankings).map(([m, codes]) => (
              <div key={m}>
                <div className="mb-1 text-xs font-medium text-ink-3">{METHOD[m]?.split("（")[0]} 前 {Math.min(10, codes.length)}</div>
                <ol className="space-y-0.5">{codes.slice(0, 10).map((c, i) => <li key={c} className="truncate"><span className="tabular text-ink-3">{i + 1}.</span> {names[c] ?? c}</li>)}</ol>
              </div>
            ))}
          </div>
        </div>
      </Card>
      <Definitions keys={["spearman", "kendall", "top_overlap", "rank_std", "top_freq"]} />
      <MethodNotes meta={exp.meta} />
    </div>
  );
}

function CompanyList({ rows, asOf }: { rows: McCompany[]; asOf: string | null }) {
  if (!rows.length) return <div className="text-[13px] text-ink-3">無</div>;
  return (
    <div className="max-h-64 space-y-1 overflow-y-auto text-[13px]">
      {rows.map((c) => (
        <div key={c.code} className="flex items-center justify-between gap-2">
          <CompanyLink code={c.code} name={c.name} asOf={asOf} />
          <span className="tabular text-xs text-ink-3">平均第 {num(c.mean_rank, 1)} 名・σ {num(c.rank_std, 1)}・<Badge tone="neutral">前 N {ratio(c.top_n_freq, 0)}</Badge></span>
        </div>
      ))}
    </div>
  );
}
