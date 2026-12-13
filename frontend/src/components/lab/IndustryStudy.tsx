"use client";

// 產業研究: industry-specific evaluation of strategies and single metrics. Each research industry is analysed on its own
// (no mixed ranking). All numbers come from the backend (/api/lab, kind "industry").

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Loading, Select, Tabs } from "@/components/ui";
import { api, del, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { num, pct, pctPlain, pval, ratio, useLabJob, type Experiment, type LabMeta } from "@/lib/lab";
import { Heatmap, SimpleBars } from "./charts";
import { ChartFrame, DataTable, Insufficient, JobBar, MethodNotes, ResultHeader } from "./common";
import { IndustrySelection, type SelectionTarget } from "./IndustrySelection";
import { allItems, OriginBadge, ResearchSettingsPanel, useResearchSettings, type Selection } from "./ResearchSettings";

// ---------------------------------------------------------------- types
export type Target = "roe_next" | "roa_next" | "return_pct";
export const TARGETS: { key: Target; label: string }[] = [
  { key: "roe_next", label: "次年 ROE" }, { key: "roa_next", label: "次年 ROA" }, { key: "return_pct", label: "後續報酬" },
];
interface Ref { id: string; title: string; url?: string; verified?: boolean }
interface LibMetric {
  key: string; name: string; category: string; unit: string; formula: string; missing_rule: string;
  direction: "desc" | "asc" | "range" | "none"; direction_label: string; range: [number, number] | null;
  valid_rule?: string; limitations?: string | string[]; references: Ref[];
  data_status: "supported" | "unsupported"; unsupported_reason?: string; rankable: boolean; custom: boolean; custom_note?: string;
  availability: Record<string, { n: number; valid: number; coverage: number | null }>; availability_period: string;
}
interface IndustryMeta {
  classification: { version: string; industries: { key: string; name: string; definition: string; count: number; group?: "sub" | "official"; broad?: boolean }[];
    sources: { name: string; url: string; retrieved: string | null }[]; status_counts: Record<string, number>; limitations: string[] };
  metric_library: LibMetric[]; config_version: string; preferences: { version: number; created_at: string | null };
  directions: Record<string, string>;
  defaults: { industries: string[]; common_metrics: string[]; industry_metrics: Record<string, string[]>;
    strategies: { strategy_id?: number; baseline?: string }[]; comparison_mode: "default" | "unified"; periods: Period[];
    selection: { mode: "top_n" | "top_pct"; top_pct: number; top_n: number }; conditions_strategy: number | null };
  limitations: string[];
}
interface Period { start: string; end: string }
export interface Rho { rho: number | null; p_value: number | null; q_value?: number | null; n: number; rho_directed: number | null; status: string; note?: string }
export interface Group { group: string; n: number; share: number | null; value_range: [number, number] | null }
export type QGroup = Group & Record<Target, { n: number; mean: number | null; median: number | null }>;
export interface Pf {
  status: string; reason?: string; pool?: number; selected?: number; selected_share?: number | null; rule?: string; target?: number | null;
  shortfall?: number; insufficient?: boolean; total_return_pct?: number | null; annualized_pct?: number | null; max_drawdown_pct?: number | null;
  sharpe?: number | null; excess_vs_industry_pct?: number | null; excess_vs_market_pct?: number | null; excluded_count?: number;
  volatility_pct?: number | null; invested_count?: number; nav?: { date: string; value: number; cum_return_pct: number }[];
  ties?: { value: number; tied: number; included: number; rule: string } | null;
}
export interface ItemOut {
  key: string; n_industry: number; n_valid: number; coverage: number | null; status: string; extreme?: number;
  missing_reasons: { reason: string; count: number }[];
  own?: Record<Target, Rho>; common?: Record<Target, Rho | null>;
  quintiles?: { n: number; actual: number; note?: string | null; groups: QGroup[] }; portfolio?: Pf;
}
export interface CondRow {
  id: string; label: string; type: string; n: number; pass_rate: number | null; fail_rate: number | null; missing_rate: number | null;
  without?: Record<Target, { rho: number | null; rho_full: number | null }>;
}
export type CondRowT = CondRow & Partial<Record<Target, { pass_median: number | null; fail_median: number | null; test: { p_value: number | null } }>>;
export interface IndRes {
  key: string; name: string; n: number; items: Record<string, ItemOut>;
  common_sample: { items: string[]; base: number; coverage: number | null } & Record<Target, number>;
  portfolio_common: { enabled: boolean; items: string[]; pool: number; target: number | null };
  targets_available: Record<Target, number>;
  benchmark: { label: string; total_return_pct: number | null; annualized_pct: number | null; max_drawdown_pct: number | null; invested_count?: number;
    nav?: { date: string; value: number; cum_return_pct: number }[] } | null;
  overlap: { keys: string[]; matrix: (number | null)[][] };
  conditions: { item: string; name: string; n: number; base: Record<Target, number | null>; conditions: CondRowT[]; note: string } | null;
}
export interface PeriodRes {
  start: string; end: string; base_fy: string | null; next_fy: string | null; next_fy_note?: string;
  market: { available: boolean; label?: string; total_return_pct?: number | null; reason?: string };
  industries: Record<string, IndRes>;
}
export interface ItemPub { key: string; name: string; kind: "rules" | "piotroski" | "metric"; direction: string | null; range: [number, number] | null;
  strategy_id: number | null; version: number | null; data_status: string; unsupported_reason: string | null; selects: boolean;
  // recorded since per-item settings (older experiments do not have them)
  selection?: Selection | null; selection_default?: Selection | null; selection_label?: string; selection_default_label?: string | null;
  overridden?: boolean; override_note?: string | null; condition_only?: boolean }
export type Measure = "rho_roe_next" | "rho_roa_next" | "rho_return" | "excess_vs_industry_pct" | "coverage";
export type Cell = { item: string; industry: string; status: string; directed: boolean; portfolio: string } & Record<Measure, number | null> & Record<string, unknown>;
export interface IndustryData {
  industries: { key: string; name: string; definition: string; n: number }[]; items: Record<string, ItemPub>;
  per_industry: Record<string, string[]>; periods: PeriodRes[]; matrix: { cells: Record<string, Cell>; note: string };
  tests: number; limitations: string[]; rules: Record<string, unknown>;
}

export const STATUS: Record<string, string> = {
  small_sample: "樣本不足", no_variance: "無變異", unsupported: "資料尚未支援", no_data: "無資料",
  no_selection_rule: "不選股", no_direction: "未設方向", no_selection: "不選股", empty: "無入選",
};
export const DIR_LABEL: Record<string, string> = { desc: "高值優先", asc: "低值優先", range: "區間", none: "不設方向" };

// ---------------------------------------------------------------- setup
export function IndustryStudy({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  const { data: im, error, reload } = useApi<IndustryMeta>("/api/lab/industry/meta");
  // loading a template remounts the form with the template's settings
  const [seed, setSeed] = useState<{ params?: Record<string, unknown>; n: number }>({ params: initial, n: 0 });
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!im) return <Loading label="載入產業研究設定…" />;
  return <IndustryForm key={seed.n} meta={meta} im={im} reload={reload} initial={seed.params} onOpen={onOpen}
    onLoad={(params) => setSeed({ params, n: seed.n + 1 })} />;
}

interface Template { id: number; name: string; description: string; params: Record<string, unknown>; updated_at: string | null }

function TemplateBar({ current, onLoad }: { current: () => Record<string, unknown>; onLoad: (p: Record<string, unknown>) => void }) {
  const { data, reload } = useApi<Template[]>("/api/lab/templates");
  const [pick, setPick] = useState<number | "">("");
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const t = data?.find((x) => x.id === pick);
  async function act(fn: () => Promise<unknown>, ok: string) {
    setMsg(null);
    try { await fn(); reload(); setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  }
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg bg-well px-3 py-2 text-[13px]">
      <span className="text-[12px] text-ink-3">研究範本</span>
      <Select className="w-64" value={pick} onChange={(e) => setPick(e.target.value ? Number(e.target.value) : "")}>
        <option value="">{data?.length ? "選擇範本…" : "尚無範本"}</option>
        {data?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
      </Select>
      <Button size="sm" variant="secondary" disabled={!t} onClick={() => t && onLoad(t.params)}>載入</Button>
      <Button size="sm" variant="ghost" disabled={!t} onClick={() => t && act(() => api(`/api/lab/templates/${t.id}`, { method: "PUT", json: { name: t.name, description: t.description, params: current() } }), "已用目前設定更新範本")}>以目前設定更新</Button>
      <Button size="sm" variant="ghost" disabled={!t} onClick={() => t && act(async () => { await del(`/api/lab/templates/${t.id}`); setPick(""); }, "已刪除範本")}>刪除</Button>
      <span className="mx-1 h-4 w-px bg-line" />
      {saving ? (
        <>
          <Input className="w-56" value={name} onChange={(e) => setName(e.target.value)} placeholder="範本名稱" />
          <Button size="sm" variant="primary" disabled={!name.trim()} onClick={() => act(async () => { await post("/api/lab/templates", { name, params: current() }); setSaving(false); setName(""); }, "已儲存範本")}>儲存</Button>
          <Button size="sm" variant="ghost" onClick={() => setSaving(false)}>取消</Button>
        </>
      ) : <Button size="sm" variant="ghost" onClick={() => setSaving(true)}>另存為範本</Button>}
      {t?.description && <span className="w-full text-[12px] text-ink-3">{t.description}</span>}
      {msg && <span className={`w-full text-[12px] ${msg.ok ? "text-ink-3" : "text-bad-ink"}`}>{msg.text}</span>}
    </div>
  );
}

function IndustryForm({ meta, im, reload, initial, onOpen, onLoad }:
  { meta: LabMeta; im: IndustryMeta; reload: () => void; initial?: Record<string, unknown>; onOpen?: (id: number) => void;
    onLoad: (p: Record<string, unknown>) => void }) {
  const init = initial as Record<string, never> | undefined;
  const d = im.defaults;
  const indName = (k: string) => im.classification.industries.find((i) => i.key === k)?.name ?? k;
  const libName = (k: string) => im.metric_library.find((m) => m.key === k)?.name ?? k;
  const [industries, setIndustries] = useState<string[]>(init?.industries ?? d.industries);
  const [strategies, setStrategies] = useState<string[]>(() =>
    ((init?.strategies ?? d.strategies) as { strategy_id?: number; baseline?: string }[])
      .map((r) => (r.baseline ? `b:${r.baseline}` : `s:${r.strategy_id}`))
      .filter((k) => k.startsWith("b:") || meta.strategies.some((x) => `s:${x.id}` === k)));  // deleted strategies drop out
  const [mode, setMode] = useState<"default" | "unified">(init?.comparison_mode ?? (init ? "unified" : d.comparison_mode));
  const [common, setCommon] = useState<string[]>(init?.common_metrics ?? d.common_metrics);
  const [indMetrics, setIndMetrics] = useState<Record<string, string[]>>(init?.industry_metrics ?? d.industry_metrics ?? {});
  const [methods, setMethods] = useState<{ full_sample: boolean; quintiles: boolean; portfolio: boolean }>(
    init?.methods ?? { full_sample: true, quintiles: true, portfolio: true });
  const [periods, setPeriods] = useState<Period[]>(init?.periods ?? d.periods);
  const [sel, setSel] = useState<{ mode: "top_n" | "top_pct"; top_n: number; top_pct: number }>(() => {
    const s = init?.selection as { mode?: string; top_n?: number; top_pct?: number } | undefined;
    return { mode: s?.mode === "top_n" ? "top_n" : "top_pct", top_n: s?.top_n ?? d.selection.top_n, top_pct: s?.top_pct ?? d.selection.top_pct };
  });
  const [commonSample, setCommonSample] = useState<boolean>(init?.common_sample ?? true);
  const [capital, setCapital] = useState<number>(init?.capital ?? 1_000_000);
  const [fees, setFees] = useState<boolean>(init?.include_fees ?? true);
  const [divs, setDivs] = useState<boolean>(init?.include_dividends ?? true);
  const [rf, setRf] = useState<number>(init?.rf_pct ?? 1.5);
  const [minSel, setMinSel] = useState<number>(init?.min_selected ?? 5);
  const ruleIds = strategies.filter((k) => k.startsWith("s:")).map((k) => Number(k.slice(2)));
  const [condId, setCondId] = useState<number | null>(init?.conditions_strategy ?? d.conditions_strategy ?? null);
  const condValid = condId !== null && meta.strategies.some((x) => x.id === condId) ? condId : null;
  const settings = useResearchSettings();
  const [name, setName] = useState("");
  const [expId, setExpId] = useState<number | null>(null);
  const job = useLabJob();

  const supported = im.metric_library.filter((m) => m.data_status === "supported");
  const badPeriod = periods.some((p) => !p.start || !p.end || p.end <= p.start);
  const noItems = !strategies.length && !common.length && industries.every((i) => !(indMetrics[i] ?? []).length);
  const invalid = !industries.length || !periods.length || badPeriod || noItems || strategies.length > 8;
  const toggle = (xs: string[], x: string, on: boolean) => (on ? [...xs, x] : xs.filter((y) => y !== x));
  // the selection each chosen item will use (mode A: its own default; mode B: overridden where rankable)
  const chosenSettings = settings.data ? allItems(settings.data).filter((x) =>
    (x.kind === "rules" && strategies.includes(`s:${x.id}`)) || (x.kind === "piotroski" && strategies.includes("b:piotroski")) ||
    (x.kind === "metric" && (common.includes(x.key) || industries.some((i) => (indMetrics[i] ?? []).includes(x.key))))) : [];
  const [step, setStep] = useState(0);
  const stepError = (k: number): string | null => {
    if (k === 0) {
      if (!industries.length) return "請至少選一個產業";
      if (noItems) return "請至少選一個策略或指標";
      if (strategies.length > 8) return "策略最多 8 個";
    }
    if (k === 1) {
      if (!periods.length) return "請至少設定一個研究期間";
      if (badPeriod) return "每期結束日要晚於選股日";
    }
    return null;
  };
  const stratName = (k: string) => k.startsWith("b:")
    ? meta.baselines.find((b) => b.key === k.slice(2))?.name ?? k.slice(2)
    : (() => { const s = meta.strategies.find((x) => `s:${x.id}` === k); return s ? `${s.name}（v${s.version}）` : k; })();
  const extra = industries.filter((i) => (indMetrics[i] ?? []).length);
  const condName = condValid !== null ? meta.strategies.find((x) => x.id === condValid)?.name ?? `#${condValid}` : null;
  const review: ReviewRow[] = [
    { key: true, label: "產業", value: industries.map(indName).join("、") || "未選", short: `${industries.length} 個` },
    { key: true, label: "策略", value: strategies.map(stratName).join("、") || "無", short: `${strategies.length} 個` },
    { key: true, label: "共同指標", value: common.map(libName).join("、") || "無", short: `${common.length} 個` },
    { label: "產業額外指標", value: extra.map((i) => `${indName(i)}：${(indMetrics[i] ?? []).map(libName).join("、")}`) },
    { label: "分析方法", value: [methods.full_sample && "全樣本相關", methods.quintiles && "五分位分組", methods.portfolio && "投資組合回測"].filter(Boolean).join("、") || "無" },
    { key: true, label: "期間", value: periods.map((p) => `${p.start || "?"} → ${p.end || "?"}`).join("；"), short: `${periods.length} 期` },
    { key: true, label: "比較模式", value: mode === "default"
        ? "A．依各項目預設設定（入選家數可能不同）"
        : `B．統一選股：${sel.mode === "top_n" ? `前 ${sel.top_n} 名` : `前 ${sel.top_pct}%`}（只覆寫本次實驗，不改預設）`,
      short: mode === "default" ? "A 依預設" : `B 統一 ${sel.mode === "top_n" ? `前 ${sel.top_n} 名` : `前 ${sel.top_pct}%`}` },
    { label: "各項目選股方式", value: chosenSettings.map((x) => `${x.name}：${x.selection_label}`) },
    { label: "投資組合母體", value: commonSample ? "共同可評估母體（每個項目都能評估的企業）" : "各項目自己的可評估母體" },
    { label: "入選家數下限", value: `${minSel} 家（不足只提醒，不補入）` },
    { label: "條件分析", value: condName ? `${condName}${!ruleIds.includes(condValid as number) ? "（只做條件分析，不參與投資組合）" : ""}` : "不做" },
    { label: "交易假設", value: `初始資金 ${capital.toLocaleString()} 元；${fees ? "計入" : "不計"}手續費與證交稅；${divs ? "計入" : "不計"}股利；無風險利率 ${rf}%` },
  ];

  const params = () => ({
    industries, periods, comparison_mode: mode,
    strategies: strategies.map((k) => (k.startsWith("b:") ? { baseline: k.slice(2) } : { strategy_id: Number(k.slice(2)) })),
    common_metrics: common, industry_metrics: Object.fromEntries(industries.map((i) => [i, indMetrics[i] ?? []]).filter(([, v]) => v.length)),
    methods, selection: sel.mode === "top_n" ? { mode: "top_n", top_n: sel.top_n } : { mode: "top_pct", top_pct: sel.top_pct },
    common_sample: commonSample, capital, include_fees: fees, include_dividends: divs, rf_pct: rf,
    conditions_strategy: condValid, min_selected: minSel,
  });
  async function run() {
    const id = await job.start("industry", name, params());
    if (id) { setExpId(id); onOpen?.(id); }
  }

  const chip = (on: boolean) => `flex cursor-pointer items-center gap-2 rounded-lg px-3 py-1.5 text-[13px] shadow-[inset_0_0_0_1px_var(--color-line-strong)] ${on ? "bg-well text-ink" : "text-ink-2"}`;
  const label = "mb-1.5 text-[12px] font-medium text-ink-3";

  return (
    <div className="space-y-5">
      <Card title="產業研究設定" subtitle="每個研究產業分別計算樣本、排名與分組；不同產業不混合排名。只使用真實財報與股價，缺值不當成 0。">
        <TemplateBar current={params} onLoad={onLoad} />
        <ol className="mb-5 flex flex-wrap items-center gap-2 text-[13px]">
          {STEPS.map((t, k) => (
            <li key={t} className="flex items-center gap-2">
              {k > 0 && <span className="h-px w-6 bg-line-strong" aria-hidden />}
              <button type="button" onClick={() => setStep(k)} disabled={k > step && stepError(step) !== null}
                className={`flex items-center gap-2 rounded-full px-3 py-1 ${k === step ? "bg-well text-ink font-medium" : "text-ink-3"} disabled:cursor-not-allowed`}>
                <span className={`grid h-5 w-5 place-items-center rounded-full text-[11px] ${k <= step ? "bg-pill text-on-pill" : "shadow-[inset_0_0_0_1px_var(--color-line-strong)]"}`}>{k + 1}</span>{t}
              </button>
            </li>
          ))}
        </ol>
        {step === 0 && <div className="space-y-4">
          <div>
            <div className={label}>研究產業（分類版本 {im.classification.version}；已選 {industries.length} 個）</div>
            {(() => {
              const all = im.classification.industries;
              const sub = all.filter((i) => i.group === "sub");
              const off = all.filter((i) => i.group !== "sub");
              const item = (i: (typeof all)[number]) => (
                <label key={i.key} className={chip(industries.includes(i.key))} title={i.definition}>
                  <input type="checkbox" checked={industries.includes(i.key)} onChange={(e) => setIndustries(toggle(industries, i.key, e.target.checked))} />
                  {i.name}<span className="text-xs text-ink-3">{i.count} 家</span>
                  {i.count < 10 && <span className="text-xs text-warn-ink" title="少於 10 家：不計算相關係數與五分位">樣本少</span>}
                  {i.broad && <span className="text-xs text-ink-3" title="綜合類別，組內業務差異大">綜合</span>}
                </label>
              );
              const bulk = (keys: string[], on: boolean) => setIndustries(on ? [...new Set([...industries, ...keys])] : industries.filter((k) => !keys.includes(k)));
              const links = (keys: string[]) => (
                <span className="ml-2 inline-flex gap-2 font-normal">
                  <button type="button" className="underline" onClick={() => bulk(keys, true)}>全選</button>
                  <button type="button" className="underline" onClick={() => bulk(keys, false)}>清除</button>
                </span>
              );
              return (
                <div className="space-y-3">
                  <div>
                    <div className="mb-1 text-[12px] text-ink-3">半導體次產業（櫃買中心產業價值鏈，互斥歸類）{links(sub.map((i) => i.key))}</div>
                    <div className="flex flex-wrap gap-2">{sub.map(item)}</div>
                  </div>
                  <div>
                    <div className="mb-1 text-[12px] text-ink-3">官方產業別（證交所／櫃買中心）{links(off.map((i) => i.key))}
                      <button type="button" className="ml-2 underline" onClick={() => bulk(off.filter((i) => i.count >= 10 && !i.broad).map((i) => i.key), true)}>只選 10 家以上、非綜合類別</button>
                    </div>
                    <div className="flex flex-wrap gap-2">{off.map(item)}</div>
                  </div>
                  <p className="text-[12px] text-ink-3">半導體業另含設備、材料、通路等其他環節，不納入任何研究產業；金融保險業未匯入。每個產業分別計算，產業越多執行越久。</p>
                </div>
              );
            })()}
          </div>
          <div>
            <div className={label}>比較的策略（每個產業都會評估；最多 8 個）</div>
            <div className="flex flex-wrap gap-2">
              {[...meta.strategies.map((s) => ({ k: `s:${s.id}`, l: `${s.name}（v${s.version}）` })),
                ...meta.baselines.filter((b) => b.kind === "piotroski" || b.key === "piotroski").map((b) => ({ k: `b:${b.key}`, l: b.name }))]
                .map((o) => (
                  <label key={o.k} className={chip(strategies.includes(o.k))}>
                    <input type="checkbox" checked={strategies.includes(o.k)} onChange={(e) => setStrategies(toggle(strategies, o.k, e.target.checked))} />{o.l}
                  </label>
                ))}
            </div>
          </div>
          <div>
            <div className={label}>比較的財務指標（每個產業都會評估；方向與選股方式取自下方「預設研究設定」）</div>
            <div className="flex flex-wrap gap-2">
              {supported.map((m) => (
                <label key={m.key} className={chip(common.includes(m.key))}>
                  <input type="checkbox" checked={common.includes(m.key)} onChange={(e) => setCommon(toggle(common, m.key, e.target.checked))} />{m.name}
                </label>
              ))}
            </div>
          </div>
          <details className="rounded-lg bg-well px-3 py-2">
            <summary className="cursor-pointer text-[13px] text-ink-2">
              個別產業額外指標（選填）：{industries.filter((i) => (indMetrics[i] ?? []).length).map((i) => `${indName(i)} ${(indMetrics[i] ?? []).map(libName).join("、")}`).join("；") || "未設定"}
            </summary>
            <div className="mt-3 space-y-3">
              {industries.map((i) => (
                <div key={i}>
                  <div className="mb-1 flex items-center gap-2 text-[12px] text-ink-3">
                    {indName(i)}
                    <button type="button" className="underline" onClick={() => setIndMetrics({ ...indMetrics, [i]: [] })}>清除</button>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {im.metric_library.map((m) => {
                      const on = (indMetrics[i] ?? []).includes(m.key);
                      return (
                        <label key={m.key} className={chip(on)} title={m.data_status !== "supported" ? m.unsupported_reason : undefined}>
                          <input type="checkbox" checked={on} onChange={(e) => setIndMetrics({ ...indMetrics, [i]: toggle(indMetrics[i] ?? [], m.key, e.target.checked) })} />
                          {m.name}{m.data_status !== "supported" && <span className="text-xs text-ink-3">（資料尚未支援）</span>}
                        </label>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </details>
        </div>}
        {step === 1 && <div className="space-y-4">
          <div>
            <div className={label}>分析方法</div>
            <div className="flex flex-wrap gap-4 text-[13px] text-ink-2">
              {([["full_sample", "全樣本相關（Spearman）"], ["quintiles", "五分位分組"], ["portfolio", "投資組合回測"]] as const).map(([k, l]) => (
                <label key={k} className="flex items-center gap-2">
                  <input type="checkbox" checked={methods[k]} onChange={(e) => setMethods({ ...methods, [k]: e.target.checked })} />{l}
                </label>
              ))}
            </div>
          </div>
          <div>
            <div className={label}>研究期間（選股日 → 觀察期結束；1–6 期）</div>
            <div className="space-y-2">
              {periods.map((p, k) => (
                <div key={k} className="flex flex-wrap items-center gap-2">
                  <Input type="date" className="w-40" value={p.start} onChange={(e) => setPeriods(periods.map((x, j) => (j === k ? { ...x, start: e.target.value } : x)))} />
                  <span className="text-ink-3">→</span>
                  <Input type="date" className="w-40" value={p.end} onChange={(e) => setPeriods(periods.map((x, j) => (j === k ? { ...x, end: e.target.value } : x)))} />
                  {periods.length > 1 && <Button size="sm" variant="ghost" onClick={() => setPeriods(periods.filter((_, j) => j !== k))}>移除</Button>}
                </div>
              ))}
              {periods.length < 6 && (
                <Button size="sm" variant="secondary" onClick={() => setPeriods([...periods, { start: "", end: "" }])}>新增期間</Button>
              )}
            </div>
          </div>
        <div>
          <div className={label}>比較模式</div>
          <div className="grid gap-2 md:grid-cols-2">
            {([["default", "A．依各策略預設設定執行", "每個策略與指標用自己的評估方向、門檻與選股方式；入選家數可能不同，比較的是完整策略的實際表現，未隔離家數差異。"],
              ["unified", "B．統一選股條件比較", "本次實驗暫時用同一個 Top N／Top X% 取代可排名項目的選取數量（不修改預設設定）；必要條件、有效值限制與區間照舊，無法排名的項目不納入投資組合。"]] as const).map(([v, t, h]) => (
              <label key={v} className={`flex cursor-pointer gap-2 rounded-lg px-3 py-2 text-[13px] shadow-[inset_0_0_0_1px_var(--color-line-strong)] ${mode === v ? "bg-well" : ""}`}>
                <input type="radio" name="cmp-mode" className="mt-1" checked={mode === v} onChange={() => setMode(v)} />
                <span><span className="font-medium text-ink">{t}</span><span className="mt-0.5 block text-[12px] text-ink-3">{h}</span></span>
              </label>
            ))}
          </div>
          {!!chosenSettings.length && (
            <details className="mt-2 text-[12.5px] text-ink-2">
              <summary className="cursor-pointer text-ink-3">各項目的選股方式（{mode === "default" ? "依預設設定" : "統一比較時以實驗結果標示實際覆寫"}）</summary>
              <ul className="mt-2 space-y-1">
                {chosenSettings.map((x) => (
                  <li key={x.key} className="flex flex-wrap items-center gap-1.5">
                    <span className="text-ink">{x.name}</span>：<span>{x.selection_label}</span><OriginBadge s={x.selection as Selection} />
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
        <div className="grid gap-4 md:grid-cols-3 lg:grid-cols-4">
          {mode === "unified" && (
            <>
              <Field label="統一選股條件">
                <Select value={sel.mode} onChange={(e) => setSel({ ...sel, mode: e.target.value as "top_n" | "top_pct" })}>
                  <option value="top_pct">前 X%</option>
                  <option value="top_n">前 N 名</option>
                </Select>
              </Field>
              {sel.mode === "top_pct" ? (
                <Field label="前 X%（1–100）" hint="家數 = ⌈X% × 母體⌉，至少 1 家">
                  <Input type="number" min={1} max={100} value={sel.top_pct} onChange={(e) => setSel({ ...sel, top_pct: Number(e.target.value) })} />
                </Field>
              ) : (
                <Field label="前 N 名"><Input type="number" min={1} max={500} value={sel.top_n} onChange={(e) => setSel({ ...sel, top_n: Number(e.target.value) })} /></Field>
              )}
            </>
          )}
          <Field label="入選家數下限" hint="少於此數只標示提醒，不補入">
            <Input type="number" min={1} max={100} value={minSel} onChange={(e) => setMinSel(Number(e.target.value))} />
          </Field>
          <Field label="策略條件分析" hint={condValid !== null && !ruleIds.includes(condValid) ? "此策略未勾選比較：只做條件分析，不參與投資組合" : "可選任一規則策略"}>
            <Select value={condValid ?? ""} onChange={(e) => setCondId(e.target.value ? Number(e.target.value) : null)}>
              <option value="">不做條件分析</option>
              {meta.strategies.map((s) => <option key={s.id} value={s.id}>{s.name}（v{s.version}）</option>)}
            </Select>
          </Field>
          <Field label="初始資金（元）"><Input type="number" min={10000} step={100000} value={capital} onChange={(e) => setCapital(Number(e.target.value))} /></Field>
          <Field label="無風險利率（%／年）" hint="用於 Sharpe"><Input type="number" step={0.1} value={rf} onChange={(e) => setRf(Number(e.target.value))} /></Field>
          <div className="flex flex-col justify-end gap-1.5 pb-1 text-[13px] text-ink-2 md:col-span-2">
            <label className="flex items-center gap-2"><input type="checkbox" checked={fees} onChange={(e) => setFees(e.target.checked)} />計入手續費 0.1425% 與證交稅 0.3%</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={divs} onChange={(e) => setDivs(e.target.checked)} />計入現金與股票股利</label>
            <label className="flex items-center gap-2" title="只限定「每個選股項目都能評估」的企業，各項目再套用自己的選股條件；不要求企業符合其他項目的條件。統一比較時各項目取相同家數，不足不補。">
              <input type="checkbox" checked={commonSample} onChange={(e) => setCommonSample(e.target.checked)} />投資組合使用共同可評估母體
            </label>
          </div>
        </div>
        </div>}
        {step === 2 && <Review rows={review} />}
        {step < 2 && (
          <div className="mt-5 rounded-lg bg-well px-3 py-2 text-[12.5px] text-ink-2">
            <span className="mr-2 text-ink-3">目前設定</span>
            {review.filter((r) => r.key).map((r) => <span key={r.label} className="mr-3 inline-block">{r.label}：<span className="text-ink">{r.short ?? r.value}</span></span>)}
          </div>
        )}
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          {step > 0 && <Button variant="ghost" onClick={() => setStep(step - 1)}>上一步</Button>}
          {step < 2 ? (
            <>
              <Button variant="primary" onClick={() => setStep(step + 1)} disabled={stepError(step) !== null}>下一步：{STEPS[step + 1]}</Button>
              {stepError(step) && <span className="text-xs text-ink-3">{stepError(step)}</span>}
            </>
          ) : (
            <>
              <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="實驗名稱（可留白）" className="w-64" />
              <Button variant="primary" onClick={run} loading={job.running} disabled={invalid || job.running}>確認並執行產業研究</Button>
              {invalid && <span className="text-xs text-ink-3">{stepError(0) ?? stepError(1)}</span>}
            </>
          )}
        </div>
        <div className="mt-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
      </Card>
      <ResearchSettingsPanel onChanged={() => { reload(); settings.reload(); }} details={(k) => {
        const m = im.metric_library.find((x) => x.key === k);
        return m ? <MetricDetails m={m} indName={indName} industries={industries} /> : null;
      }} />
      {expId && <Loader id={expId} />}
    </div>
  );
}

const STEPS = ["研究對象", "實驗設定", "確認執行"] as const;
interface ReviewRow { label: string; value: string | string[]; short?: string; key?: boolean }
function Review({ rows }: { rows: ReviewRow[] }) {
  return (
    <div>
      <p className="mb-3 text-[13px] text-ink-2">執行前請確認以下設定；執行後可在結果頁「研究總覽」看到同一份設定。</p>
      <dl className="divide-y divide-line rounded-lg shadow-[inset_0_0_0_1px_var(--color-line)]">
        {rows.map((r) => (
          <div key={r.label} className="grid gap-1 px-3 py-2 text-[13px] md:grid-cols-[9rem_1fr]">
            <dt className="text-ink-3">{r.label}</dt>
            <dd className="text-ink">{Array.isArray(r.value) ? (r.value.length ? <ul className="space-y-0.5">{r.value.map((v) => <li key={v}>{v}</li>)}</ul> : "無") : r.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

// ---------------------------------------------------------------- indicator details (objective definition)
function MetricDetails({ m, indName, industries }: { m: LibMetric; indName: (k: string) => string; industries: string[] }) {
  const lim = Array.isArray(m.limitations) ? m.limitations : m.limitations ? [m.limitations] : [];
  const cov = Object.entries(m.availability).filter(([k]) => industries.includes(k));
  return (
    <div className="mt-2 max-w-xl space-y-1 text-[12px] leading-relaxed text-ink-3">
      <div>公式：{m.formula}</div>
      {m.valid_rule && <div>有效值限制：{m.valid_rule}</div>}
      <div>缺值規則：{m.missing_rule}</div>
      {lim.map((l) => <div key={l}>限制：{l}</div>)}
      {m.data_status !== "supported" && <div>資料：{m.unsupported_reason}</div>}
      {!!cov.length && <div>資料覆蓋（{m.availability_period}，已選產業）：{cov.map(([k, v]) => `${indName(k)} ${v.valid}/${v.n}`).join("・")}</div>}
      {!!m.references.length && (
        <div>參考：
          <ul className="ml-4 list-disc">
            {m.references.map((r) => <li key={r.id}>{r.url ? <a className="underline" href={r.url} target="_blank" rel="noreferrer">{r.title}</a> : r.title}</li>)}
          </ul>
          <div className="mt-1">參考文獻說明此指標的研究背景，不代表已證明適合任何產業選股。</div>
        </div>
      )}
    </div>
  );
}

function Loader({ id }: { id: number }) {
  const { data, error } = useApi<Experiment<IndustryData>>(`/api/lab/experiments/${id}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入結果…" />;
  return <IndustryResult exp={data} />;
}

// ---------------------------------------------------------------- results
export const rhoOf = (r: Rho | null | undefined, directed: boolean) => (r ? (directed ? r.rho_directed : r.rho) : null);
export function RhoCell({ r, directed }: { r: Rho | null | undefined; directed: boolean }) {
  if (!r) return <span className="text-ink-3">—</span>;
  const v = rhoOf(r, directed);
  if (v === null) return <span className="text-xs text-ink-3" title={r.note}>{STATUS[r.status] ?? "—"}（n={r.n}）</span>;
  return <span className="tabular">{num(v, 3)}<span className="ml-1 text-xs text-ink-3">n={r.n}</span></span>;
}

export function IndustryResult({ exp }: { exp: Experiment<IndustryData> }) {
  const r = exp.result;
  const [ind, setInd] = useState(r.industries[0]?.key ?? "");
  const [pi, setPi] = useState(0);
  const per = r.periods[pi];
  const res = per?.industries[ind];
  const itemName = (k: string) => r.items[k]?.name ?? k;
  const firstItem = Object.keys(r.items).find((k) => !r.items[k].condition_only) ?? "";
  const [sel, setSel] = useState<SelectionTarget>({ period: r.periods[0]?.start ?? "", industry: r.industries[0]?.key ?? "", item: firstItem });
  const selRef = useRef<HTMLDivElement>(null);
  const showCompanies = (item: string) => {
    setSel({ period: per.start, industry: ind, item, scope: "selected", view: "list" });
    requestAnimationFrame(() => selRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };
  const m = exp.meta as typeof exp.meta & { classification?: { version: string }; selection_rule?: string;
    metric_settings?: { config_version?: string; preference_version?: number } };
  return (
    <div className="space-y-5">
      <ResultHeader exp={exp} />
      {/* 1. overview */}
      <Card title="研究總覽" subtitle={`分類版本 ${m.classification?.version ?? "—"}・指標設定 ${m.metric_settings?.config_version ?? "—"}（使用者第 ${m.metric_settings?.preference_version ?? 0} 版）・${m.selection_rule ?? ""}`}>
        {r.industries.length > 7 ? (
          <>
            <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
              <span className="tabular text-[22px] font-light">{r.industries.length} <span className="text-[13px] text-ink-3">個研究產業</span></span>
              <span className="tabular text-[22px] font-light">{r.periods.length} <span className="text-[13px] text-ink-3">期</span></span>
              <span className="text-xs text-ink-3">共 {r.tests} 次相關檢定，另列 BH 校正 q 值</span>
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {r.industries.map((i) => (
                <span key={i.key} title={i.definition} className="rounded-full bg-well px-2.5 py-0.5 text-[12px] text-ink-2">
                  {i.name} <span className="tabular text-ink-3">{i.n} 家</span>
                </span>
              ))}
            </div>
          </>
        ) : (
        <div className="grid gap-3 md:grid-cols-4">
          {r.industries.map((i) => (
            <div key={i.key} className="rounded-lg bg-well px-4 py-3" title={i.definition}>
              <div className="text-[12px] text-ink-3">{i.name}</div>
              <div className="tabular text-[22px] font-light">{i.n} <span className="text-[13px] text-ink-3">家</span></div>
              <div className="text-xs text-ink-3">{(r.per_industry[i.key] ?? []).length} 個策略／指標</div>
            </div>
          ))}
          <div className="rounded-lg bg-well px-4 py-3">
            <div className="text-[12px] text-ink-3">期間與檢定</div>
            <div className="tabular text-[22px] font-light">{r.periods.length} <span className="text-[13px] text-ink-3">期</span></div>
            <div className="text-xs text-ink-3">共 {r.tests} 次相關檢定，另列 BH 校正 q 值</div>
          </div>
        </div>
        )}
        <ul className="mt-4 list-disc space-y-1 pl-5 text-[12.5px] text-ink-3">
          {r.periods.map((p) => <li key={p.start}>{p.start} → {p.end}：財報基準 {p.base_fy ?? "—"}、次年 {p.next_fy ?? "—"}{p.next_fy_note ? `（${p.next_fy_note}）` : ""}</li>)}
        </ul>
        <ItemSettings r={r} />
        <details className="mt-3 text-[12.5px] text-ink-3">
          <summary className="cursor-pointer">研究限制（{r.limitations.length}）</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
        </details>
      </Card>

      {/* 2. matrix */}
      <Matrix r={r} itemName={itemName} />

      {/* 3. per industry */}
      <Card title="個別產業研究" subtitle="選擇產業與期間；所有數字只在該產業的研究母體內計算。">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          {r.industries.length <= 6
            ? <Tabs small value={ind} onChange={setInd} items={r.industries.map((i) => ({ value: i.key, label: i.name }))} />
            : <Select className="w-56" value={ind} onChange={(e) => setInd(e.target.value)}>
                {r.industries.map((i) => <option key={i.key} value={i.key}>{i.name}（{i.n} 家）</option>)}
              </Select>}
          <Select className="w-64" value={pi} onChange={(e) => setPi(Number(e.target.value))}>
            {r.periods.map((p, k) => <option key={p.start} value={k}>{p.start} → {p.end}</option>)}
          </Select>
        </div>
        {!res ? <Empty>這一期沒有此產業的結果</Empty> : <IndustryDetail key={`${ind}-${pi}`} res={res} per={per} r={r} itemName={itemName} minSel={Number(exp.params.min_selected ?? 5)} onShowCompanies={showCompanies} />}
      </Card>

      {/* 3b. company-level selection (stored results only) */}
      <div ref={selRef} className="scroll-mt-4">
        <Card title="入選企業明細" subtitle="每個策略／指標實際選出的企業與逐家資料；全部取自本次實驗保存的選股日（PIT）結果，不重新選股。">
          {sel.period && sel.industry && sel.item
            ? <IndustrySelection expId={exp.id} periods={r.periods} industries={r.industries} items={r.items}
                perIndustry={r.per_industry} target={sel} onTarget={setSel} />
            : <Empty>這個實驗沒有可顯示的項目</Empty>}
        </Card>
      </div>

      {/* 4. strategy condition analysis */}
      {res?.conditions && <Conditions key={`${ind}-${pi}`} c={res.conditions} industry={ind} industryName={res.name} item={r.items[res.conditions.item]} />}
      <MethodNotes meta={exp.meta} />
    </div>
  );
}

export function Matrix({ r, itemName }: { r: IndustryData; itemName: (k: string) => string }) {
  const [measure, setMeasure] = useState<Measure>("rho_roe_next");
  const keys = [...new Set(r.industries.flatMap((i) => r.per_industry[i.key] ?? []))];
  const fmt = (v: number | null) => measure === "coverage" ? ratio(v) : measure === "excess_vs_industry_pct" ? pct(v) : num(v, 3);
  // many industries: industries as rows, strategies / metrics as columns
  const flip = r.industries.length > keys.length;
  const indName = (k: string) => r.industries.find((i) => i.key === k)?.name ?? k;
  const itemLabel = (k: string) => <>{itemName(k)}
    {r.items[k]?.kind === "metric" && <span className="ml-1 text-xs font-normal text-ink-3">{DIR_LABEL[r.items[k].direction ?? "none"]}</span>}</>;
  const cell = (ik: string, k: string) => {
    const c = r.matrix.cells[`${ik}|${k}`];
    if (!c) return <span className="text-ink-3">不適用</span>;
    const v = c[measure];
    const nP = c[`${measure}_n_periods`] as number;
    const why = c.status !== "ok" ? STATUS[c.status] : measure === "excess_vs_industry_pct" && c.portfolio !== "ok" ? STATUS[c.portfolio] : null;
    return why && v === null ? <Badge tone={c.status === "unsupported" ? "warn" : "neutral"}>{why}</Badge>
      : <>{fmt(v)}{v !== null && <span className="ml-1 text-xs text-ink-3">({nP})</span>}</>;
  };
  return (
    <Card title="產業 × 策略比較矩陣" subtitle={r.matrix.note}>
      <div className="mb-3">
        <Tabs small value={measure} onChange={setMeasure} items={[
          { value: "rho_roe_next", label: "ρ 次年 ROE" }, { value: "rho_roa_next", label: "ρ 次年 ROA" },
          { value: "rho_return", label: "ρ 後續報酬" }, { value: "excess_vs_industry_pct", label: "超額報酬（相對產業基準）" },
          { value: "coverage", label: "資料覆蓋率" }]} />
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead><tr className="text-left text-[12px] text-ink-3">
            <th className="py-2 pr-3 font-medium">{flip ? "產業" : "策略／指標"}</th>
            {(flip ? keys : r.industries.map((i) => i.key)).map((c) => (
              <th key={c} className="py-2 pr-3 text-right font-medium">{flip ? itemLabel(c) : indName(c)}</th>))}
          </tr></thead>
          <tbody>
            {(flip ? r.industries.map((i) => i.key) : keys).map((row) => (
              <tr key={row} className="border-t border-line">
                <td className="whitespace-nowrap py-2 pr-3">{flip ? <>{indName(row)}<span className="ml-1 text-xs text-ink-3">{r.industries.find((i) => i.key === row)?.n} 家</span></> : itemLabel(row)}</td>
                {(flip ? keys : r.industries.map((i) => i.key)).map((col) => {
                  const [ik, k] = flip ? [row, col] : [col, row];
                  return <td key={col} className="py-2 pr-3 text-right tabular">{cell(ik, k)}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function IndustryDetail({ res, per, r, itemName, minSel, onShowCompanies }: { res: IndRes; per: PeriodRes; r: IndustryData; itemName: (k: string) => string; minSel: number; onShowCompanies: (item: string) => void }) {
  const [target, setTarget] = useState<Target>("roe_next");
  const keys = Object.keys(res.items);
  const quintileKeys = keys.filter((k) => res.items[k].quintiles);
  const [qk, setQk] = useState(quintileKeys[0] ?? "");
  const q = res.items[qk]?.quintiles;
  const directed = (k: string) => r.items[k]?.kind === "metric" ? ["desc", "asc"].includes(r.items[k].direction ?? "") : true;
  const tLabel = TARGETS.find((t) => t.key === target)!.label;
  const pfRows = keys.filter((k) => res.items[k].portfolio).map((k) => ({ k, ...res.items[k].portfolio! }));
  return (
    <div className="space-y-5">
      <div className="text-[12.5px] text-ink-3">
        研究母體 {res.n} 家；共同有效樣本 {res.common_sample.base} 家（{ratio(res.common_sample.coverage)}），
        其中有次年 ROE {res.common_sample.roe_next}、次年 ROA {res.common_sample.roa_next}、後續報酬 {res.common_sample.return_pct} 家。
        {res.portfolio_common.enabled && ` 投資組合共同母體 ${res.portfolio_common.pool} 家，每個項目目標 ${res.portfolio_common.target ?? "—"} 家。`}
      </div>
      <div>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="text-[13px] font-medium">全樣本有效性</div>
          <Tabs small value={target} onChange={setTarget} items={TARGETS.map((t) => ({ value: t.key, label: t.label }))} />
        </div>
        <DataTable rows={keys} rowKey={(k) => k} pageSize={50} cols={[
          { key: "n", label: "策略／指標", value: (k) => itemName(k) },
          { key: "cov", label: "覆蓋率", align: "right", value: (k) => res.items[k].coverage,
            render: (k) => res.items[k].status === "unsupported" ? <Badge tone="warn">資料尚未支援</Badge>
              : <span title={res.items[k].missing_reasons.map((x) => `${x.reason}：${x.count}`).join("\n")}>{res.items[k].n_valid}/{res.items[k].n_industry}（{ratio(res.items[k].coverage)}）</span> },
          { key: "own", label: `自身樣本 ρ（${tLabel}）`, align: "right", value: (k) => rhoOf(res.items[k].own?.[target], directed(k)),
            render: (k) => <RhoCell r={res.items[k].own?.[target]} directed={directed(k)} /> },
          { key: "q", label: "p／q", align: "right", render: (k) => { const x = res.items[k].own?.[target];
            return x?.p_value != null ? <span className="text-xs text-ink-3">{pval(x.p_value)}／{pval(x.q_value)}</span> : "—"; } },
          { key: "com", label: "共同樣本 ρ", align: "right", value: (k) => rhoOf(res.items[k].common?.[target], directed(k)),
            render: (k) => <RhoCell r={res.items[k].common?.[target]} directed={directed(k)} /> },
          { key: "cq", label: "p／q", align: "right", render: (k) => { const x = res.items[k].common?.[target];
            return x?.p_value != null ? <span className="text-xs text-ink-3">{pval(x.p_value)}／{pval(x.q_value)}</span> : "—"; } },
        ]} />
        <p className="mt-1 text-xs text-ink-3">由高至低／由低至高的指標與策略顯示方向調整後 ρ（ρ &gt; 0 代表排序越前、後續值越高）；不設方向與區間指標顯示原始 ρ。滑過覆蓋率可看缺值原因。</p>
      </div>

      {q && (
        <ChartFrame title={`五分位分組：${itemName(qk)}`} unit="%" period={`${per.start} → ${per.end}`}
          subtitle={`依原始值由低至高分組（Q1 最低），同值不拆開；實際 ${q.actual} 組・n=${q.n}${q.note ? `・${q.note}` : ""}`}
          actions={<Select className="w-44" value={qk} onChange={(e) => setQk(e.target.value)}>{quintileKeys.map((k) => <option key={k} value={k}>{itemName(k)}</option>)}</Select>}>
          <SimpleBars label={`${tLabel} 中位數`} yFmt={(v) => `${v.toFixed(1)}%`}
            rows={q.groups.map((g) => ({ name: g.group, value: g[target].median, n: g[target].n }))} />
          <table className="mt-3 w-full text-[12.5px]">
            <thead><tr className="text-left text-ink-3"><th className="py-1 font-medium">組別</th><th className="py-1 text-right font-medium">家數</th>
              <th className="py-1 text-right font-medium">值範圍</th>{TARGETS.map((t) => <th key={t.key} className="py-1 text-right font-medium">{t.label} 中位數（n）</th>)}</tr></thead>
            <tbody>{q.groups.map((g) => (
              <tr key={g.group} className="border-t border-line">
                <td className="py-1">{g.group}</td><td className="py-1 text-right tabular">{g.n}</td>
                <td className="py-1 text-right tabular">{g.value_range ? `${num(g.value_range[0])} – ${num(g.value_range[1])}` : "—"}</td>
                {TARGETS.map((t) => <td key={t.key} className="py-1 text-right tabular">{pctPlain(g[t.key].median)}<span className="ml-1 text-ink-3">({g[t.key].n})</span></td>)}
              </tr>))}
            </tbody>
          </table>
        </ChartFrame>
      )}

      {!!pfRows.length && (
        <div>
          <div className="mb-2 text-[13px] font-medium">投資組合</div>
          <DataTable rows={pfRows} rowKey={(x) => x.k} pageSize={50} cols={[
            { key: "n", label: "策略／指標", value: (x) => itemName(x.k) },
            { key: "s", label: "入選／母體", align: "right", value: (x) => x.selected ?? null, render: (x) => x.status === "ok" || x.status === "empty"
              ? <span className="inline-flex items-center gap-1.5">
                  <button type="button" onClick={() => onShowCompanies(x.k)} title="查看入選企業名單"
                    className="tabular underline decoration-line-strong underline-offset-2 hover:decoration-ink">{x.selected}/{x.pool}</button>{x.insufficient && <Insufficient n={x.selected ?? 0} min={minSel} />}
                  {!!x.shortfall && <span className="text-xs text-ink-3" title="目標家數不足，不補入">少 {x.shortfall}</span>}</span>
              : <Badge>{STATUS[x.status] ?? x.status}</Badge> },
            { key: "ret", label: "總報酬", align: "right", value: (x) => x.total_return_pct, render: (x) => pct(x.total_return_pct) },
            { key: "ann", label: "年化", align: "right", value: (x) => x.annualized_pct, render: (x) => pct(x.annualized_pct) },
            { key: "mdd", label: "最大回撤", align: "right", value: (x) => x.max_drawdown_pct, render: (x) => pct(x.max_drawdown_pct) },
            { key: "sh", label: "Sharpe", align: "right", value: (x) => x.sharpe, render: (x) => num(x.sharpe) },
            { key: "ei", label: "相對產業基準", align: "right", value: (x) => x.excess_vs_industry_pct, render: (x) => pct(x.excess_vs_industry_pct) },
            { key: "em", label: "相對大盤", align: "right", value: (x) => x.excess_vs_market_pct, render: (x) => pct(x.excess_vs_market_pct) },
            { key: "rule", label: "選股規則", render: (x) => <span className="text-xs text-ink-3" title={x.ties ? `門檻值 ${x.ties.value} 有 ${x.ties.tied} 家同值，納入 ${x.ties.included} 家；${x.ties.rule}` : undefined}>
              {x.rule ?? x.reason}{r.items[x.k]?.overridden && <span className="ml-1"><Badge tone="accent">本次覆寫</Badge></span>}</span> },
          ]} />
          <p className="mt-1 text-xs text-ink-3">
            {res.benchmark ? `${res.benchmark.label}：總報酬 ${pct(res.benchmark.total_return_pct)}・年化 ${pct(res.benchmark.annualized_pct)}・最大回撤 ${pct(res.benchmark.max_drawdown_pct)}。` : ""}
            大盤（{per.market.label ?? "—"}）：{per.market.available ? `總報酬 ${pct(per.market.total_return_pct)}` : `無法取得——${per.market.reason ?? ""}`}。
          </p>
        </div>
      )}

      {res.overlap.keys.length >= 2 && (
        <ChartFrame title="入選名單重疊（Jaccard）" period={`${per.start} → ${per.end}`} subtitle="1 = 名單完全相同；0 = 完全不重疊">
          <Heatmap labels={res.overlap.keys.map(itemName)} matrix={res.overlap.matrix} />
        </ChartFrame>
      )}
    </div>
  );
}

/** Per item: the saved default, the spec this experiment used, and why they differ (stored with the experiment). */
export function ItemSettings({ r }: { r: IndustryData }) {
  const items = Object.values(r.items);
  if (!items.some((x) => x.selection_default !== undefined)) {
    return <p className="mt-3 text-[12.5px] text-ink-3">此實驗建立於「各項目獨立研究設定」之前，所有可排名項目使用同一個選股規則（見上方說明）。</p>;
  }
  return (
    <details className="mt-3 text-[12.5px]" open>
      <summary className="cursor-pointer text-ink-3">各項目的選股設定（預設 → 本次使用）</summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full">
          <thead><tr className="text-left text-[12px] text-ink-3">
            <th className="py-1 pr-3 font-medium">項目</th><th className="py-1 pr-3 font-medium">預設設定</th>
            <th className="py-1 pr-3 font-medium">本次使用</th><th className="py-1 font-medium">說明</th></tr></thead>
          <tbody>
            {items.map((x) => (
              <tr key={x.key} className="border-t border-line align-top">
                <td className="py-1.5 pr-3 text-ink">{x.name}{x.condition_only && <span className="ml-1 text-xs text-ink-3">（僅條件分析）</span>}</td>
                <td className="py-1.5 pr-3 text-ink-2"><span className="inline-flex flex-wrap items-center gap-1.5">{x.selection_default_label ?? "—"}<OriginBadge s={x.selection_default} /></span></td>
                <td className="py-1.5 pr-3 text-ink-2">{x.selects ? <span className="inline-flex flex-wrap items-center gap-1.5">{x.selection_label}{x.overridden && <Badge tone="accent">本次覆寫</Badge>}</span> : <span className="text-ink-3">不參與投資組合</span>}</td>
                <td className="py-1.5 text-ink-3">{x.override_note && x.override_note !== "與預設相同" ? x.override_note : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function Conditions({ c, industry, industryName, item }:
  { c: NonNullable<IndRes["conditions"]>; industry: string; industryName: string; item?: ItemPub }) {
  const [target, setTarget] = useState<Target>("roe_next");
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(`${c.name}（衍生）`);
  const [hyp, setHyp] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const router = useRouter();
  async function derive() {
    if (!item?.strategy_id) return;
    setBusy(true); setErr(null);
    try {
      const s = await post<{ id: number }>(`/api/strategies/${item.strategy_id}/derive`,
        { name, research_industries: [industry], hypothesis: hyp, reason: `策略條件分析（${industryName}）`, exploratory: true });
      router.push(`/strategies/${s.id}`);
    } catch (e) { setErr((e as Error).message); setBusy(false); }
  }
  return (
    <Card title={`策略條件分析：${c.name}（${industryName}）`} subtitle={c.note}
      actions={item?.strategy_id ? <Button size="sm" variant="secondary" onClick={() => setOpen(!open)}>建立衍生策略</Button> : undefined}>
      {open && (
        <div className="mb-4 rounded-lg bg-well p-4">
          <p className="mb-3 text-[12.5px] text-ink-3">會複製「{c.name}」目前版本的定義，另建一個衍生策略並記錄來源；不會修改原策略，也不會自動調整或最佳化任何條件。建立後請在策略頁自行修改。</p>
          <div className="grid gap-3 md:grid-cols-2">
            <Field label="新策略名稱"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="研究假說（可留白）"><Input value={hyp} onChange={(e) => setHyp(e.target.value)} placeholder="想驗證的假說（選填）" /></Field>
          </div>
          <div className="mt-3 flex items-center gap-2">
            <Button size="sm" variant="primary" loading={busy} disabled={busy || !name.trim()} onClick={derive}>建立並前往編輯</Button>
            {err && <span className="text-xs text-bad-ink">{err}</span>}
          </div>
        </div>
      )}
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-ink-3">
        <span>可評估 {c.n} 家；全部條件的 ρ（{TARGETS.find((t) => t.key === target)!.label}）：{num(c.base[target], 3)}</span>
        <Tabs small value={target} onChange={setTarget} items={TARGETS.map((t) => ({ value: t.key, label: t.label }))} />
      </div>
      <DataTable rows={c.conditions} rowKey={(x) => x.id} pageSize={50} cols={[
        { key: "l", label: "條件", value: (x) => x.label, render: (x) => <span>{x.label}<span className="ml-1 text-xs text-ink-3">{x.type === "hard" ? "硬性" : "軟性"}</span></span> },
        { key: "p", label: "通過", align: "right", value: (x) => x.pass_rate, render: (x) => ratio(x.pass_rate) },
        { key: "f", label: "未通過", align: "right", value: (x) => x.fail_rate, render: (x) => ratio(x.fail_rate) },
        { key: "m", label: "資料不足", align: "right", value: (x) => x.missing_rate, render: (x) => ratio(x.missing_rate) },
        { key: "pm", label: "通過組中位數", align: "right", render: (x) => pctPlain(x[target]?.pass_median) },
        { key: "fm", label: "未通過組中位數", align: "right", render: (x) => pctPlain(x[target]?.fail_median) },
        { key: "mw", label: "Mann–Whitney p", align: "right", render: (x) => pval(x[target]?.test?.p_value) },
        { key: "w", label: "移除後 ρ", align: "right", value: (x) => x.without?.[target]?.rho ?? null,
          render: (x) => x.without ? num(x.without[target]?.rho, 3) : <span className="text-xs text-ink-3">硬性條件不適用</span> },
      ]} />
    </Card>
  );
}
