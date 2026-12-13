"use client";

/**
 * Industry study report: five views over one stored experiment (overview, performance, financial signals,
 * selected companies, strategy diagnosis) sharing one set of filters (period, industry, target).
 * Everything is read from the stored result; nothing is recalculated or re-selected here.
 */
import { AlertTriangle, ArrowRight, CheckCircle2, Info } from "lucide-react";
import Link from "next/link";
import { useMemo, useState, type ReactNode } from "react";
import { Badge, Card, Empty, Select, Tabs } from "@/components/ui";
import { useChartTheme } from "@/components/charts";
import { num, pct, pctPlain, pval, ratio, type Experiment } from "@/lib/lab";
import { DivergingHeatmap, Lines, ShareBars, SignedBars, SimpleBars } from "./charts";
import { ChartFrame, DataTable, Insufficient } from "./common";
import { IndustrySelection, type SelectionTarget } from "./IndustrySelection";
import {
  Conditions, DIR_LABEL, ItemSettings, Matrix, RhoCell, rhoOf, STATUS, TARGETS,
  type IndRes, type IndustryData, type PeriodRes, type Target,
} from "./IndustryStudy";

type View = "overview" | "performance" | "signals" | "companies" | "diagnosis";
const VIEWS: { value: View; label: string }[] = [
  { value: "overview", label: "研究總覽" }, { value: "performance", label: "投資績效" }, { value: "signals", label: "財務訊號" },
  { value: "companies", label: "入選企業" }, { value: "diagnosis", label: "策略診斷" },
];
const Q = 0.05;   // significance shown in summaries and charts (BH-adjusted q-value)

// ---------------------------------------------------------------- small pieces
/** Chart first; the complete numbers are one click away. */
function WithTable({ children, table, label = "數據表" }: { children: ReactNode; table: ReactNode; label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      {children}
      <div className="mt-2">
        <button type="button" onClick={() => setOpen(!open)} className="text-xs text-ink-3 underline decoration-line-strong underline-offset-2 hover:text-ink">
          {open ? `收合${label}` : `顯示${label}`}
        </button>
        {open && <div className="mt-2">{table}</div>}
      </div>
    </div>
  );
}

function Tip({ children }: { children: ReactNode }) {
  return <span className="inline-flex items-start gap-1.5 text-xs text-ink-3"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{children}</span>;
}

function Finding({ tone = "neutral", children, onGo, go }: { tone?: "neutral" | "warn" | "good"; children: ReactNode; onGo?: () => void; go?: string }) {
  const icon = tone === "warn" ? <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn-ink" />
    : tone === "good" ? <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-good-ink" /> : <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-3" />;
  return (
    <li className="flex items-start gap-2 text-[13px] text-ink-2">
      {icon}<span className="flex-1">{children}</span>
      {onGo && <button type="button" onClick={onGo} className="inline-flex shrink-0 items-center gap-0.5 text-xs text-ink-3 hover:text-ink">{go ?? "看證據"}<ArrowRight className="h-3 w-3" /></button>}
    </li>
  );
}

const directedOf = (r: IndustryData, k: string) => (r.items[k]?.kind === "metric" ? ["desc", "asc"].includes(r.items[k].direction ?? "") : true);

// ---------------------------------------------------------------- overview: traceable findings computed from stored numbers
interface Filters { pi: number; ind: string; target: Target }

function findings(r: IndustryData, target: Target, minSel: number) {
  const tLabel = TARGETS.find((t) => t.key === target)!.label;
  return r.industries.map((ind) => {
    const keys = (r.per_industry[ind.key] ?? []).filter((k) => !r.items[k]?.condition_only);
    const out: { tone: "neutral" | "warn" | "good"; text: ReactNode; view?: View; item?: string }[] = [];
    // correlation: significant periods per item (q-value), never only the raw p-value
    const sig = keys.map((k) => {
      const per = r.periods.map((p) => p.industries[ind.key]?.items[k]?.own?.[target]).filter(Boolean);
      const hits = per.filter((x) => x!.q_value !== null && x!.q_value !== undefined && x!.q_value < Q);
      const vals = per.map((x) => rhoOf(x, directedOf(r, k))).filter((v): v is number => v !== null);
      return { k, hits: hits.length, n: per.length, mean: vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null,
        pos: hits.filter((x) => (rhoOf(x, directedOf(r, k)) ?? 0) > 0).length };
    }).filter((x) => x.hits > 0).sort((a, b) => b.hits - a.hits || Math.abs(b.mean ?? 0) - Math.abs(a.mean ?? 0));
    if (sig.length) {
      const top = sig.slice(0, 3).map((x) => `${r.items[x.k].name}（${x.hits}/${x.n} 期顯著，平均 ρ ${num(x.mean, 2)}${x.pos < x.hits ? "，含負相關期" : ""}）`);
      out.push({ tone: "good", text: <>與{tLabel}的排名相關在校正後顯著（q &lt; {Q}）：{top.join("、")}{sig.length > 3 ? ` 等 ${sig.length} 項` : ""}。</>, view: "signals" });
    } else {
      out.push({ tone: "neutral", text: <>沒有任何項目與{tLabel}的相關在校正後顯著（q &lt; {Q}）；目前的數字不足以區分各項目。</>, view: "signals" });
    }
    // portfolios: mean excess vs the self-built industry benchmark, only over periods that had holdings
    const pf = keys.map((k) => {
      const ps = r.periods.map((p) => p.industries[ind.key]?.items[k]?.portfolio).filter(Boolean);
      const ex = ps.map((x) => x!.excess_vs_industry_pct).filter((v): v is number => v !== null && v !== undefined);
      return { k, ex, empty: ps.filter((x) => x!.status === "empty" || (x!.status === "ok" && !x!.selected)).length,
        thin: ps.filter((x) => x!.insufficient).length, selects: ps.some((x) => x!.status === "ok" || x!.status === "empty") };
    }).filter((x) => x.selects);
    const ranked = pf.filter((x) => x.ex.length).map((x) => ({ ...x, mean: x.ex.reduce((a, b) => a + b, 0) / x.ex.length }))
      .sort((a, b) => b.mean - a.mean);
    if (ranked.length) {
      const t = ranked[0];
      out.push({ tone: "neutral", item: t.k, view: "performance", text: <>平均相對產業基準超額報酬最高的是 {r.items[t.k].name}（{pct(t.mean)}，{t.ex.length} 期有持股）；
        這是歷史回測數字，不代表最佳策略{t.thin ? `，且有 ${t.thin} 期入選家數少於 ${minSel} 家` : ""}。</> });
    }
    const empty = pf.filter((x) => x.empty > 0);
    if (empty.length) out.push({ tone: "warn", view: "companies", item: empty[0].k,
      text: <>沒有入選企業的期間（不計報酬，不當作 0%）：{empty.map((x) => `${r.items[x.k].name} ${x.empty} 期`).join("、")}。</> });
    const thin = pf.filter((x) => x.thin > 0 && x.empty < r.periods.length);
    if (thin.length) out.push({ tone: "warn", view: "performance",
      text: <>入選家數少於 {minSel} 家、結果不穩定：{thin.map((x) => `${r.items[x.k].name} ${x.thin} 期`).join("、")}。</> });
    // data
    const low = keys.filter((k) => {
      const it = r.periods[r.periods.length - 1]?.industries[ind.key]?.items[k];
      return it && it.status !== "unsupported" && (it.coverage ?? 1) < 0.8;
    });
    const unsupported = keys.filter((k) => r.items[k]?.data_status === "unsupported");
    if (unsupported.length) out.push({ tone: "warn", text: <>資料尚未支援、未計算：{unsupported.map((k) => r.items[k].name).join("、")}。</> });
    if (low.length) out.push({ tone: "warn", view: "signals", text: <>最近一期資料覆蓋率低於 80%：{low.map((k) => r.items[k].name).join("、")}。</> });
    if (ind.n < 30) out.push({ tone: "warn", text: <>樣本只有 {ind.n} 家，單期結果很不穩定。</> });
    return { ind, out };
  });
}

function Overview({ exp, f, go }: { exp: Experiment<IndustryData>; f: Filters; go: (v: View, p?: Partial<Filters & { item: string }>) => void }) {
  const r = exp.result;
  const minSel = Number(exp.params.min_selected ?? 5);
  const fs = useMemo(() => findings(r, f.target, minSel), [r, f.target, minSel]);
  const m = exp.meta as typeof exp.meta & { classification?: { version: string }; comparison_mode?: string;
    metric_settings?: { config_version?: string; preference_version?: number }; mode_text?: string; selection_rule?: string };
  const nItems = Object.values(r.items).filter((x) => !x.condition_only).length;
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { k: "研究產業", v: r.industries.length, s: r.industries.map((i) => i.name).join("、") },
          { k: "企業", v: r.industries.reduce((a, b) => a + b.n, 0), s: "各產業分別計算，不混合排名" },
          { k: "比較項目", v: nItems, s: m.comparison_mode === "unified" ? "統一選股條件比較" : "依各項目原有設定比較" },
          { k: "研究期間", v: r.periods.length, s: `${r.periods[0]?.start} 起；共 ${r.tests} 次相關檢定` },
        ].map((x) => (
          <div key={x.k} className="pane px-5 py-4">
            <div className="text-[12px] text-ink-3">{x.k}</div>
            <div className="tabular mt-1 text-[28px] font-light leading-none">{x.v}</div>
            <div className="mt-1.5 truncate text-xs text-ink-3" title={x.s}>{x.s}</div>
          </div>
        ))}
      </div>

      <Card title="重點摘要" subtitle={`程式依本次實驗保存的數字產生，點「看證據」可追溯到對應圖表；評估目標：${TARGETS.find((t) => t.key === f.target)!.label}。相關不代表因果，也不構成投資建議。`}>
        <div className="grid gap-4 lg:grid-cols-2">
          {fs.map(({ ind, out }) => (
            <div key={ind.key} className="rounded-xl bg-well/60 px-4 py-3">
              <div className="mb-2 flex items-baseline justify-between">
                <span className="text-[14px] font-semibold">{ind.name}</span>
                <span className="tabular text-xs text-ink-3">{ind.n} 家</span>
              </div>
              <ul className="space-y-1.5">
                {out.map((x, i) => (
                  <Finding key={i} tone={x.tone} onGo={x.view ? () => go(x.view!, { ind: ind.key, ...(x.item ? { item: x.item } : {}) }) : undefined}>{x.text}</Finding>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Card>

      <Card title="研究設定與方法" subtitle={`分類版本 ${m.classification?.version ?? "—"}・指標設定 ${m.metric_settings?.config_version ?? "—"}・${m.mode_text ?? m.selection_rule ?? ""}`}>
        <ul className="list-disc space-y-1 pl-5 text-[12.5px] text-ink-3">
          {r.periods.map((p) => <li key={p.start}>{p.start} → {p.end}：財報基準 {p.base_fy ?? "—"}、次年 {p.next_fy ?? "—"}{p.next_fy_note ? `（${p.next_fy_note}）` : ""}</li>)}
        </ul>
        <ItemSettings r={r} />
        <details className="mt-3 text-[12.5px] text-ink-3">
          <summary className="cursor-pointer">研究限制（{r.limitations.length}）</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
        </details>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- performance
function Performance({ exp, res, per, onCompanies }: { exp: Experiment<IndustryData>; res: IndRes; per: PeriodRes; onCompanies: (k: string) => void }) {
  const r = exp.result;
  const c = useChartTheme();
  const minSel = Number(exp.params.min_selected ?? 5);
  const keys = Object.keys(res.items).filter((k) => res.items[k].portfolio && !r.items[k]?.condition_only);
  const held = keys.filter((k) => (res.items[k].portfolio?.nav?.length ?? 0) > 1);
  // colour follows the entity: a series keeps its slot while others are toggled
  const [slots, setSlots] = useState<Record<string, number>>(() => Object.fromEntries(held.slice(0, 5).map((k, i) => [k, i + 1])));
  const toggle = (k: string) => setSlots((s) => {
    if (k in s) return Object.fromEntries(Object.entries(s).filter(([x]) => x !== k));
    const used = new Set(Object.values(s));
    const free = [1, 2, 3, 4, 5].find((i) => !used.has(i));
    return free ? { ...s, [k]: free } : s;
  });
  const shown = held.filter((k) => k in slots);
  const benchNav = useMemo(() => res.benchmark?.nav ?? [], [res.benchmark]);
  const rows = useMemo(() => {
    const byDate = new Map<string, Record<string, string | number | null>>();
    const add = (key: string, nav: { date: string; cum_return_pct: number }[]) => nav.forEach((p) => {
      const row = byDate.get(p.date) ?? { date: p.date };
      row[key] = p.cum_return_pct; byDate.set(p.date, row);
    });
    if (benchNav.length) add("bench", benchNav);
    shown.forEach((k) => add(k, res.items[k].portfolio!.nav!));
    return [...byDate.values()].sort((a, b) => String(a.date).localeCompare(String(b.date)));
  }, [benchNav, shown, res.items]);
  const [measure, setMeasure] = useState<"total_return_pct" | "excess_vs_industry_pct" | "excess_vs_market_pct" | "sharpe" | "max_drawdown_pct">("total_return_pct");
  const mLabel = { total_return_pct: "總報酬", excess_vs_industry_pct: "相對產業基準", excess_vs_market_pct: "相對大盤", sharpe: "Sharpe", max_drawdown_pct: "最大回撤" }[measure];
  const isPct = measure !== "sharpe";
  const none = keys.filter((k) => { const p = res.items[k].portfolio!; return p.status !== "ok" || !p.selected; });
  const bars = keys.filter((k) => !none.includes(k)).map((k) => {
    const p = res.items[k].portfolio!;
    return { key: k, name: r.items[k]?.name ?? k, value: (p[measure] as number | null | undefined) ?? null, weak: !!p.insufficient,
      mark: p.insufficient ? "樣本少" : undefined,
      detail: [`入選：${p.selected}／${p.pool} 家`, `總報酬：${pct(p.total_return_pct)}`, `最大回撤：${pct(p.max_drawdown_pct)}`] };
  }).sort((a, b) => (b.value ?? -1e9) - (a.value ?? -1e9));
  const benchTotal = res.benchmark?.total_return_pct;
  return (
    <div className="space-y-5">
      <ChartFrame title="累積報酬走勢" unit="%" period={`${per.start} → ${per.end}`}
        subtitle={`${res.benchmark?.label ?? "產業基準"}（虛線）；等權重買入持有，含股利與交易成本`}
        headline={benchTotal !== null && benchTotal !== undefined ? { value: pct(benchTotal), caption: "產業基準同期總報酬" } : undefined}>
        <div className="mb-3 flex flex-wrap gap-1.5">
          {held.map((k) => {
            const on = k in slots;
            return (
              <button key={k} type="button" onClick={() => toggle(k)} aria-pressed={on}
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] ${on ? "bg-well text-ink" : "text-ink-3 shadow-[inset_0_0_0_1px_var(--color-line-strong)]"}`}>
                <span className="inline-block h-2 w-2 rounded-full" style={{ background: on ? c.series[slots[k]] : "transparent", boxShadow: on ? undefined : "inset 0 0 0 1px currentColor" }} />
                {r.items[k]?.name ?? k}
              </button>
            );
          })}
          <span className="self-center text-[11.5px] text-ink-3">最多同時顯示 5 條</span>
        </div>
        {rows.length > 1
          ? <Lines rows={rows} x="date" yFmt={(v) => `${v.toFixed(0)}%`} zero
              series={[...(benchNav.length ? [{ key: "bench", label: "產業基準", dashed: true }] : []), ...shown.map((k) => ({ key: k, label: r.items[k]?.name ?? k }))]}
              colors={[...(benchNav.length ? [c.series[0]] : []), ...shown.map((k) => c.series[slots[k]])]} />
          : <Empty>這一期沒有可畫的持股走勢</Empty>}
      </ChartFrame>

      <ChartFrame title={`各項目${mLabel}`} unit={isPct ? "%" : undefined} period={`${per.start} → ${per.end}`}
        subtitle="淡色＝入選家數不足；點長條查看入選企業"
        actions={<Select className="h-8 w-36 text-xs" value={measure} onChange={(e) => setMeasure(e.target.value as typeof measure)}>
          <option value="total_return_pct">總報酬</option><option value="excess_vs_industry_pct">相對產業基準</option>
          <option value="excess_vs_market_pct">相對大盤</option><option value="sharpe">Sharpe</option><option value="max_drawdown_pct">最大回撤</option>
        </Select>}>
        <WithTable table={<PerfTable exp={exp} res={res} keys={keys} minSel={minSel} onCompanies={onCompanies} />}>
          {bars.length ? <SignedBars rows={bars} fmt={(v) => (isPct ? pct(v) : num(v, 2))} valueLabel={mLabel} onPick={onCompanies}
            refLine={measure === "total_return_pct" && benchTotal !== null && benchTotal !== undefined ? { value: benchTotal, label: "產業基準" } : undefined} />
            : <Empty>這一期沒有任何項目有持股</Empty>}
          {!!none.length && <p className="mt-2 text-xs text-ink-3">未列入圖中（沒有入選企業或不選股，不當作 0%）：{none.map((k) => `${r.items[k]?.name ?? k}（${STATUS[res.items[k].portfolio!.status] ?? res.items[k].portfolio!.status}）`).join("、")}</p>}
        </WithTable>
      </ChartFrame>
      <Tip>大盤（{per.market.label ?? "—"}）：{per.market.available ? `同期總報酬 ${pct(per.market.total_return_pct)}` : `無法取得——${per.market.reason ?? ""}`}。產業基準為研究母體等權重買入持有的自建基準，不是官方產業指數。</Tip>
    </div>
  );
}

function PerfTable({ exp, res, keys, minSel, onCompanies }: { exp: Experiment<IndustryData>; res: IndRes; keys: string[]; minSel: number; onCompanies: (k: string) => void }) {
  const r = exp.result;
  const rows = keys.map((k) => ({ k, ...res.items[k].portfolio! }));
  return (
    <DataTable rows={rows} rowKey={(x) => x.k} pageSize={50} cols={[
      { key: "n", label: "策略／指標", value: (x) => r.items[x.k]?.name ?? x.k },
      { key: "s", label: "入選／母體", align: "right", value: (x) => x.selected ?? null, render: (x) => x.status === "ok" || x.status === "empty"
        ? <span className="inline-flex items-center gap-1.5">
            <button type="button" onClick={() => onCompanies(x.k)} className="tabular underline decoration-line-strong underline-offset-2 hover:decoration-ink">{x.selected}/{x.pool}</button>
            {x.insufficient && <Insufficient n={x.selected ?? 0} min={minSel} />}</span>
        : <Badge>{STATUS[x.status] ?? x.status}</Badge> },
      { key: "ret", label: "總報酬", align: "right", value: (x) => x.total_return_pct, render: (x) => pct(x.total_return_pct) },
      { key: "ann", label: "年化", align: "right", value: (x) => x.annualized_pct, render: (x) => pct(x.annualized_pct) },
      { key: "vol", label: "波動率", align: "right", value: (x) => x.volatility_pct ?? null, render: (x) => pct(x.volatility_pct) },
      { key: "mdd", label: "最大回撤", align: "right", value: (x) => x.max_drawdown_pct, render: (x) => pct(x.max_drawdown_pct) },
      { key: "sh", label: "Sharpe", align: "right", value: (x) => x.sharpe, render: (x) => num(x.sharpe) },
      { key: "ei", label: "相對產業基準", align: "right", value: (x) => x.excess_vs_industry_pct, render: (x) => pct(x.excess_vs_industry_pct) },
      { key: "em", label: "相對大盤", align: "right", value: (x) => x.excess_vs_market_pct, render: (x) => pct(x.excess_vs_market_pct) },
      { key: "rule", label: "選股規則", render: (x) => <span className="text-xs text-ink-3">{x.rule ?? x.reason}{r.items[x.k]?.overridden && <span className="ml-1"><Badge tone="accent">本次覆寫</Badge></span>}</span> },
    ]} />
  );
}

// ---------------------------------------------------------------- financial signals
function Signals({ exp, res, per, f, setF, onCompanies }:
  { exp: Experiment<IndustryData>; res: IndRes; per: PeriodRes; f: Filters; setF: (p: Partial<Filters>) => void; onCompanies: (k: string) => void }) {
  const r = exp.result;
  const [sample, setSample] = useState<"own" | "common">("own");
  const tLabel = TARGETS.find((t) => t.key === f.target)!.label;
  const measure = ({ roe_next: "rho_roe_next", roa_next: "rho_roa_next", return_pct: "rho_return" } as const)[f.target];
  const allKeys = [...new Set(r.industries.flatMap((i) => r.per_industry[i.key] ?? []))].filter((k) => !r.items[k]?.condition_only);
  const keys = Object.keys(res.items).filter((k) => !r.items[k]?.condition_only);
  const rho = keys.map((k) => {
    const x = (sample === "own" ? res.items[k].own?.[f.target] : res.items[k].common?.[f.target]) ?? null;
    const v = rhoOf(x, directedOf(r, k));
    const sig = x?.q_value !== null && x?.q_value !== undefined && x.q_value < Q;
    return { key: k, name: `${r.items[k]?.name ?? k}${directedOf(r, k) ? "" : "（未設方向）"}`, value: v, weak: !sig, mark: sig ? "✓" : undefined,
      detail: x ? [`有效樣本：${x.n} 家`, `p 值：${pval(x.p_value)}`, `q 值（BH 校正）：${pval(x.q_value ?? null)}`] : [], status: x?.status };
  });
  const missing = rho.filter((x) => x.value === null);
  const qKeys = keys.filter((k) => res.items[k].quintiles);
  const [qk, setQk] = useState(qKeys[0] ?? "");
  const q = res.items[qk]?.quintiles;
  return (
    <div className="space-y-5">
      <ChartFrame title={`跨產業：排名與${tLabel}的相關（各期平均）`} subtitle="藍＝排序越前、後續表現越好；橘＝相反；括號為有值期數；點格子切換到該產業">
        <WithTable table={<Matrix r={r} itemName={(k) => r.items[k]?.name ?? k} />} label="完整矩陣">
          <DivergingHeatmap rows={allKeys.map((k) => ({ key: k, label: r.items[k]?.name ?? k }))}
            cols={r.industries.map((i) => ({ key: i.key, label: i.name }))}
            value={(k, ind) => (r.matrix.cells[`${ind}|${k}`]?.[measure] as number | null | undefined) ?? null}
            text={(k, ind) => { const c = r.matrix.cells[`${ind}|${k}`]; return !c ? "不適用" : STATUS[c.status] ?? "—"; }}
            title={(k, ind) => { const c = r.matrix.cells[`${ind}|${k}`]; return c ? `${r.items[k]?.name} × ${r.industries.find((i) => i.key === ind)?.name}：${num(c[measure] as number | null, 3)}（${c[`${measure}_n_periods`] ?? 0} 期）` : "不適用"; }}
            fmt={(v) => v.toFixed(2)} onPick={(_, ind) => setF({ ind })} />
        </WithTable>
      </ChartFrame>

      <ChartFrame title={`${res.name}：各項目排名與${tLabel}的相關`} period={`${per.start} → ${per.end}`}
        subtitle={`實色＋✓＝校正後顯著（q < ${Q}）；淡色＝不顯著。有方向的項目已依方向調整（ρ > 0 代表排序越前、後續值越高）`}
        actions={<Tabs small value={sample} onChange={setSample} items={[{ value: "own", label: "各自有效樣本" }, { value: "common", label: "共同有效樣本" }]} />}>
        <WithTable table={<SignalTable r={r} res={res} keys={keys} target={f.target} />}>
          <SignedBars rows={rho.filter((x) => x.value !== null)} fmt={(v) => v.toFixed(2)} domain={[-1, 1]} valueLabel="相關係數 ρ" onPick={(k) => { setQk(res.items[k].quintiles ? k : qk); }} />
          {!!missing.length && <p className="mt-2 text-xs text-ink-3">無法計算：{missing.map((x) => `${x.name}（${STATUS[x.status ?? ""] ?? "無資料"}）`).join("、")}</p>}
        </WithTable>
      </ChartFrame>

      {q && (
        <ChartFrame title={`五分位：${r.items[qk]?.name ?? qk}`} unit="%" period={`${per.start} → ${per.end}`}
          subtitle={`依原始值由低至高分組（Q1 最低），同值不拆開；實際 ${q.actual} 組・n=${q.n}${q.note ? `・${q.note}` : ""}`}
          actions={<Select className="h-8 w-44 text-xs" value={qk} onChange={(e) => setQk(e.target.value)}>{qKeys.map((k) => <option key={k} value={k}>{r.items[k]?.name ?? k}</option>)}</Select>}>
          <WithTable table={
            <table className="w-full text-[12.5px]">
              <thead><tr className="text-left text-ink-3"><th className="py-1 font-medium">組別</th><th className="py-1 text-right font-medium">家數</th>
                <th className="py-1 text-right font-medium">值範圍</th>{TARGETS.map((t) => <th key={t.key} className="py-1 text-right font-medium">{t.label} 中位數（n）</th>)}</tr></thead>
              <tbody>{q.groups.map((g) => (
                <tr key={g.group} className="border-t border-line">
                  <td className="py-1">{g.group}</td><td className="py-1 text-right tabular">{g.n}</td>
                  <td className="py-1 text-right tabular">{g.value_range ? `${num(g.value_range[0])} – ${num(g.value_range[1])}` : "—"}</td>
                  {TARGETS.map((t) => <td key={t.key} className="py-1 text-right tabular">{pctPlain(g[t.key].median)}<span className="ml-1 text-ink-3">({g[t.key].n})</span></td>)}
                </tr>))}
              </tbody>
            </table>}>
            <SimpleBars label={`${tLabel} 中位數`} yFmt={(v) => `${v.toFixed(1)}%`}
              rows={q.groups.map((g) => ({ name: g.group, value: g[f.target].median, n: g[f.target].n }))} />
          </WithTable>
          <div className="mt-1"><button type="button" onClick={() => onCompanies(qk)} className="text-xs text-ink-3 underline decoration-line-strong underline-offset-2 hover:text-ink">查看此項目的逐家數值</button></div>
        </ChartFrame>
      )}
    </div>
  );
}

function SignalTable({ r, res, keys, target }: { r: IndustryData; res: IndRes; keys: string[]; target: Target }) {
  return (
    <DataTable rows={keys} rowKey={(k) => k} pageSize={50} cols={[
      { key: "n", label: "策略／指標", value: (k) => r.items[k]?.name ?? k,
        render: (k) => <>{r.items[k]?.name ?? k}{r.items[k]?.kind === "metric" && <span className="ml-1 text-xs text-ink-3">{DIR_LABEL[r.items[k].direction ?? "none"]}</span>}</> },
      { key: "cov", label: "覆蓋率", align: "right", value: (k) => res.items[k].coverage,
        render: (k) => res.items[k].status === "unsupported" ? <Badge tone="warn">資料尚未支援</Badge>
          : <span title={res.items[k].missing_reasons.map((x) => `${x.reason}：${x.count}`).join("\n")}>{res.items[k].n_valid}/{res.items[k].n_industry}（{ratio(res.items[k].coverage)}）</span> },
      { key: "own", label: "各自樣本 ρ", align: "right", value: (k) => rhoOf(res.items[k].own?.[target], directedOf(r, k)),
        render: (k) => <RhoCell r={res.items[k].own?.[target]} directed={directedOf(r, k)} /> },
      { key: "q", label: "p／q", align: "right", render: (k) => { const x = res.items[k].own?.[target];
        return x?.p_value != null ? <span className="text-xs text-ink-3">{pval(x.p_value)}／{pval(x.q_value)}</span> : "—"; } },
      { key: "com", label: "共同樣本 ρ", align: "right", value: (k) => rhoOf(res.items[k].common?.[target], directedOf(r, k)),
        render: (k) => <RhoCell r={res.items[k].common?.[target]} directed={directedOf(r, k)} /> },
      { key: "cq", label: "p／q", align: "right", render: (k) => { const x = res.items[k].common?.[target];
        return x?.p_value != null ? <span className="text-xs text-ink-3">{pval(x.p_value)}／{pval(x.q_value)}</span> : "—"; } },
    ]} />
  );
}

// ---------------------------------------------------------------- strategy diagnosis
function Diagnosis({ exp, res, f }: { exp: Experiment<IndustryData>; res: IndRes; f: Filters }) {
  const r = exp.result;
  const c = res.conditions;
  const tLabel = TARGETS.find((t) => t.key === f.target)!.label;
  if (!c) {
    return (
      <Card title="策略診斷">
        <Empty>這次實驗沒有指定「策略條件分析」的規則策略（建立實驗時可選擇）。</Empty>
        <div className="mt-3 text-center text-[13px]">
          <Link className="text-ink-2 underline decoration-line-strong underline-offset-2" href="/lab?tab=diagnose&sub=conditions">到「診斷與改良策略」做條件影響或權重敏感度分析</Link>
        </div>
      </Card>
    );
  }
  const item = r.items[c.item];
  const share = c.conditions.map((x) => ({ key: x.id, label: x.label, parts: [
    { label: "通過", value: x.pass_rate, tone: "good" as const }, { label: "未通過", value: x.fail_rate, tone: "bad" as const },
    { label: "資料不足", value: x.missing_rate, tone: "warn" as const }] }));
  const gap = c.conditions.map((x) => {
    const t = x[f.target];
    const d = t && t.pass_median !== null && t.fail_median !== null ? t.pass_median - t.fail_median : null;
    return { key: x.id, name: x.label, value: d, weak: !(t?.test?.p_value !== null && t?.test?.p_value !== undefined && t.test.p_value < 0.05),
      detail: [`通過組中位數：${pctPlain(t?.pass_median)}`, `未通過組中位數：${pctPlain(t?.fail_median)}`, `Mann–Whitney p：${pval(t?.test?.p_value)}`] };
  });
  const drop = c.conditions.filter((x) => x.without).map((x) => {
    const w = x.without![f.target];
    const d = w && w.rho !== null && w.rho_full !== null ? w.rho - w.rho_full : null;
    return { key: x.id, name: x.label, value: d, detail: [`全部條件 ρ：${num(w?.rho_full, 3)}`, `移除後 ρ：${num(w?.rho, 3)}`] };
  });
  return (
    <div className="space-y-5">
      <ChartFrame title={`${c.name}：各條件的通過情形`} subtitle={`${res.name}・可評估 ${c.n} 家`}>
        <ShareBars rows={share} />
      </ChartFrame>
      <div className="grid gap-5 xl:grid-cols-2">
        <ChartFrame title={`單一條件關聯：通過組 − 未通過組（${tLabel} 中位數）`} unit="百分點"
          subtitle="只比較兩組的後續表現差異，不代表移除或修改條件後的結果；淡色＝Mann–Whitney p ≥ 0.05">
          <SignedBars rows={gap.filter((x) => x.value !== null)} fmt={(v) => v.toFixed(1)} valueLabel="中位數差距" />
        </ChartFrame>
        <ChartFrame title={`移除條件後重算：ρ 的變化（${tLabel}）`}
          subtitle={`其餘軟性條件照原權重重新計分後的 ρ − 全部條件 ρ（${num(c.base[f.target], 3)}）；只適用軟性條件`}>
          {drop.some((x) => x.value !== null)
            ? <SignedBars rows={drop.filter((x) => x.value !== null)} fmt={(v) => (v > 0 ? "+" : "") + v.toFixed(3)} valueLabel="ρ 變化" />
            : <Empty>沒有可重算的軟性條件</Empty>}
        </ChartFrame>
      </div>
      <Conditions c={c} industry={res.key} industryName={res.name} item={item} />
      <Tip>權重敏感度分析不在這次實驗中執行；需要時請到 <Link className="underline" href="/lab?tab=diagnose&sub=weights">診斷與改良策略 → 權重敏感度分析</Link>。</Tip>
    </div>
  );
}

// ---------------------------------------------------------------- the report
export function IndustryReport({ exp }: { exp: Experiment<IndustryData> }) {
  const r = exp.result;
  const [view, setView] = useState<View>("overview");
  const [f, setFilters] = useState<Filters>({ pi: 0, ind: r.industries[0]?.key ?? "", target: "return_pct" });
  const firstItem = Object.keys(r.items).find((k) => !r.items[k].condition_only) ?? "";
  const [sel, setSel] = useState<Omit<SelectionTarget, "period" | "industry">>({ item: firstItem, scope: "selected", view: "list" });
  const setF = (p: Partial<Filters>) => setFilters((x) => ({ ...x, ...p }));
  const per = r.periods[f.pi];
  const res = per?.industries[f.ind];
  const go = (v: View, p?: Partial<Filters & { item: string }>) => {
    if (p) { const { item, ...rest } = p; setF(rest); if (item) setSel((s) => ({ ...s, item, scope: "selected", view: "list" })); }
    setView(v);
  };
  const onCompanies = (k: string) => go("companies", { item: k });
  const needsTarget = view === "overview" || view === "signals" || view === "diagnosis";
  const needsPlace = view !== "overview";
  return (
    <div className="space-y-4">
      <div className="sticky top-0 z-20 -mx-1 flex flex-wrap items-center gap-2 rounded-xl bg-glass-2/95 px-1 py-2 backdrop-blur">
        <Tabs value={view} onChange={setView} items={VIEWS} />
        <span className="ml-auto flex flex-wrap items-center gap-2">
          {needsPlace && (
            <>
              <Select className="h-8 w-56 text-xs" value={f.pi} onChange={(e) => setF({ pi: Number(e.target.value) })} aria-label="研究期間">
                {r.periods.map((p, i) => <option key={p.start} value={i}>{p.start} → {p.end}</option>)}
              </Select>
              <Select className="h-8 w-44 text-xs" value={f.ind} onChange={(e) => setF({ ind: e.target.value })} aria-label="研究產業">
                {r.industries.map((i) => <option key={i.key} value={i.key}>{i.name}（{i.n} 家）</option>)}
              </Select>
            </>
          )}
          {needsTarget && <Tabs small value={f.target} onChange={(t) => setF({ target: t })} items={TARGETS.map((t) => ({ value: t.key, label: t.label }))} />}
        </span>
      </div>

      {view === "overview" && <Overview exp={exp} f={f} go={go} />}
      {view !== "overview" && !res && <Empty>這一期沒有此產業的結果</Empty>}
      {view === "performance" && res && <Performance key={`${f.ind}-${f.pi}`} exp={exp} res={res} per={per} onCompanies={onCompanies} />}
      {view === "signals" && res && <Signals key={`${f.ind}-${f.pi}`} exp={exp} res={res} per={per} f={f} setF={setF} onCompanies={onCompanies} />}
      {view === "companies" && (
        <Card title="入選企業" subtitle="每個策略／指標實際選出的企業與逐家資料；全部取自本次實驗保存的選股日（PIT）結果，不重新選股。">
          <IndustrySelection sharedPlace expId={exp.id} periods={r.periods} industries={r.industries} items={r.items} perIndustry={r.per_industry}
            target={{ ...sel, period: per?.start ?? "", industry: f.ind }}
            onTarget={(t) => {
              const pi = r.periods.findIndex((p) => p.start === t.period);
              setF({ ind: t.industry, ...(pi >= 0 ? { pi } : {}) });
              setSel({ item: t.item, scope: t.scope, view: t.view });
            }} />
        </Card>
      )}
      {view === "diagnosis" && res && <Diagnosis key={`${f.ind}-${f.pi}`} exp={exp} res={res} f={f} />}
    </div>
  );
}
