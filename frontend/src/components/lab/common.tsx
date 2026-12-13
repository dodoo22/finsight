"use client";

// Shared Research Lab pieces: job progress, exportable chart frame, sortable table, company drill-down,
// method / limitation notes and metric definitions. Colours come from theme tokens only.

import { ChevronDown, Download, FileJson, FileText, Loader2, Search, X } from "lucide-react";
import Link from "next/link";
import { createContext, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { Badge, Button, cn, ErrorBox, Field, Input, Select, Th, Td } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { exportUrl, isMetricKey, metricKeyFor, type Experiment, type ExperimentMeta, type Job, type LabMeta, type StrategyRef } from "@/lib/lab";

// ---------------------------------------------------------------- job progress
export function JobBar({ job, error, onCancel }: { job: Job | null; error: string | null; onCancel: () => void }) {
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!job) return null;
  if (job.status === "cancelled") return <div className="text-[13px] text-ink-3">已取消，未儲存任何結果。</div>;
  if (job.status !== "running") return null;
  const pctDone = job.total > 0 ? Math.round((job.done / job.total) * 100) : null;
  return (
    // dark action bar: what is happening + the one action available
    <div className="flex flex-wrap items-center gap-4 rounded-xl bg-pill px-5 py-3.5 text-on-pill" role="status" aria-live="polite">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-[13px] font-medium"><Loader2 className="h-3.5 w-3.5 animate-spin" />執行中</div>
        <div className="mt-0.5 text-[12px] opacity-70">{job.message}{pctDone !== null && `（${job.done}/${job.total}）`}・可以取消，取消後不會儲存結果</div>
      </div>
      {pctDone !== null && (
        <div className="h-1 w-40 overflow-hidden rounded-full bg-on-pill/20">
          <div className="meter-fill h-1 rounded-full transition-[width] duration-500" style={{ width: `${pctDone}%` }} />
        </div>
      )}
      <button type="button" onClick={onCancel} className="h-8 rounded-md bg-on-pill px-3.5 text-[12.5px] font-medium text-pill hover:opacity-90">取消執行</button>
    </div>
  );
}

// ---------------------------------------------------------------- exportable chart frame
export interface LegendItem { label: string; color: string }
interface FrameInfo { title: string; unit?: string; source?: string; period?: string; legend?: LegendItem[] }

const FONT = `-apple-system, BlinkMacSystemFont, "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif`;

function esc(s: string) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

/** A standalone SVG of the chart with title, unit, period, legend and source drawn in. */
function chartSvg(host: HTMLElement, info: FrameInfo): { svg: string; w: number; h: number } | null {
  const src = host.querySelector("svg.recharts-surface") ?? host.querySelector("svg[data-chart]");
  if (!src) return null;
  const r = src.getBoundingClientRect();
  const cs = getComputedStyle(host);
  const ink = cs.color || "#111";
  const pane = host.closest(".pane") as HTMLElement | null;
  const bg = pane ? getComputedStyle(pane).backgroundColor : "#ffffff";
  const pad = 20;
  const legendH = info.legend?.length ? 22 : 0;
  const top = 58 + legendH;
  const w = Math.ceil(r.width) + pad * 2;
  const h = Math.ceil(r.height) + top + 40;
  const clone = src.cloneNode(true) as SVGSVGElement;
  clone.setAttribute("x", String(pad));
  clone.setAttribute("y", String(top));
  clone.setAttribute("width", String(Math.ceil(r.width)));
  clone.setAttribute("height", String(Math.ceil(r.height)));
  const sub = [info.unit && `單位：${info.unit}`, info.period && `期間：${info.period}`].filter(Boolean).join("　");
  let legend = "";
  let x = pad;
  for (const it of info.legend ?? []) {
    legend += `<circle cx="${x + 4}" cy="${58 + 6}" r="4" fill="${it.color}"/><text x="${x + 12}" y="${58 + 10}" font-size="11" fill="${ink}">${esc(it.label)}</text>`;
    x += 22 + it.label.length * 11;
  }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" font-family='${FONT}'>
<rect width="100%" height="100%" fill="${bg}"/>
<text x="${pad}" y="28" font-size="15" font-weight="600" fill="${ink}">${esc(info.title)}</text>
${sub ? `<text x="${pad}" y="47" font-size="11.5" fill="${ink}" opacity="0.65">${esc(sub)}</text>` : ""}
${legend}
${new XMLSerializer().serializeToString(clone)}
<text x="${pad}" y="${h - 14}" font-size="10.5" fill="${ink}" opacity="0.6">${esc(`資料來源：${info.source ?? "FinSight 策略研究"}　由程式計算，非投資建議`)}</text>
</svg>`;
  return { svg, w, h };
}

function download(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

function exportChart(host: HTMLElement | null, info: FrameInfo, format: "svg" | "png") {
  if (!host) return;
  const out = chartSvg(host, info);
  if (!out) return;
  const name = info.title.replace(/[\\/:*?"<>|\s]+/g, "_");
  const blob = new Blob([out.svg], { type: "image/svg+xml;charset=utf-8" });
  if (format === "svg") return download(blob, `${name}.svg`);
  const img = new Image();
  img.onload = () => {
    const c = document.createElement("canvas");
    c.width = out.w * 2;
    c.height = out.h * 2;
    const g = c.getContext("2d");
    if (!g) return;
    g.scale(2, 2);
    g.drawImage(img, 0, 0);
    c.toBlob((b) => b && download(b, `${name}.png`), "image/png");
  };
  img.src = URL.createObjectURL(blob);
}

export function ChartFrame({ title, subtitle, unit, source, period, legend, children, actions, className, headline }:
  FrameInfo & { subtitle?: ReactNode; children: ReactNode; actions?: ReactNode; className?: string;
    /** the chart's takeaway as a big number + caption above the plot */
    headline?: { value: ReactNode; caption: ReactNode } }) {
  const ref = useRef<HTMLDivElement>(null);
  const info = { title, unit, source, period, legend };
  return (
    <section className={cn("pane", className)}>
      <header className="flex items-start justify-between gap-6 px-5 pt-4">
        <div className="min-w-0">
          <h3 className="text-[14.5px] font-semibold text-ink">{title}</h3>
          <p className="mt-1 text-xs leading-relaxed text-ink-3">
            {[unit && `單位：${unit}`, period && `期間：${period}`].filter(Boolean).join("・")}
            {subtitle && <>{unit || period ? "・" : ""}{subtitle}</>}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {actions}
          <span className="inline-flex items-center rounded-full bg-well p-0.5 text-[11.5px] text-ink-3">
            <Download className="mx-1.5 h-3 w-3" aria-hidden="true" />
            <button type="button" onClick={() => exportChart(ref.current, info, "svg")} title="下載 SVG" className="rounded-full px-2 py-0.5 transition-colors hover:bg-glass hover:text-ink">SVG</button>
            <button type="button" onClick={() => exportChart(ref.current, info, "png")} title="下載 PNG" className="rounded-full px-2 py-0.5 transition-colors hover:bg-glass hover:text-ink">PNG</button>
          </span>
        </div>
      </header>
      {headline && (
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-5 pt-4">
          <span className="tabular text-[32px] font-light leading-none tracking-[-0.01em] text-ink">{headline.value}</span>
          <span className="text-[12.5px] text-ink-3">{headline.caption}</span>
        </div>
      )}
      <div ref={ref} className="px-3 pb-4 pt-2 text-ink">{children}</div>
    </section>
  );
}

// ---------------------------------------------------------------- sortable / filterable table
export interface Col<T> {
  key: string; label: ReactNode; value?: (r: T) => number | string | null | undefined;
  render?: (r: T) => ReactNode; align?: "right"; className?: string; title?: string;
}

export function DataTable<T>({ rows, cols, search, initialSort, pageSize = 25, rowKey, empty = "沒有資料", onRow }:
  { rows: T[]; cols: Col<T>[]; search?: (r: T) => string; initialSort?: { key: string; dir: "asc" | "desc" };
    pageSize?: number; rowKey: (r: T, i: number) => string; empty?: ReactNode; onRow?: (r: T) => void }) {
  const [sort, setSort] = useState(initialSort ?? null);
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(pageSize);
  const shown = useMemo(() => {
    let out = q && search ? rows.filter((r) => search(r).toLowerCase().includes(q.toLowerCase())) : rows;
    const col = sort && cols.find((c) => c.key === sort.key);
    if (col?.value) {
      const v = col.value;
      out = [...out].sort((a, b) => {
        const x = v(a), y = v(b);
        if (x === null || x === undefined) return 1;   // missing values always last
        if (y === null || y === undefined) return -1;
        const d = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "zh-TW");
        return sort!.dir === "asc" ? d : -d;
      });
    }
    return out;
  }, [rows, q, search, sort, cols]);
  return (
    <div>
      {search && (
        <div className="mb-2 flex items-center gap-2">
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-ink-3" />
            <Input value={q} onChange={(e) => { setQ(e.target.value); setLimit(pageSize); }} placeholder="搜尋代號、名稱或產業" className="w-full pl-8" />
          </div>
          <span className="text-xs text-ink-3">{shown.length.toLocaleString()} 筆</span>
        </div>
      )}
      <div className="max-h-[520px] overflow-auto rounded-lg border border-line">
        <table className="w-full text-[13px]">
          <thead>
            <tr>
              {cols.map((c) => (
                <Th key={c.key} className={cn(c.align === "right" && "text-right", c.className)}
                  onClick={c.value ? () => setSort((s) => ({ key: c.key, dir: s?.key === c.key && s.dir === "desc" ? "asc" : "desc" })) : undefined}
                  sorted={sort?.key === c.key ? sort.dir : null}>
                  <span title={c.title}>{c.label}</span>
                </Th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.slice(0, limit).map((r, i) => (
              <tr key={rowKey(r, i)} className={cn("hover:bg-well/60", onRow && "cursor-pointer")} onClick={onRow ? () => onRow(r) : undefined}>
                {cols.map((c) => (
                  <Td key={c.key} className={cn("py-2", c.align === "right" && "tabular text-right", c.className)}>
                    {c.render ? c.render(r) : String(c.value?.(r) ?? "—")}
                  </Td>
                ))}
              </tr>
            ))}
            {shown.length === 0 && <tr><Td colSpan={cols.length} className="py-6 text-center text-ink-3">{empty}</Td></tr>}
          </tbody>
        </table>
      </div>
      {shown.length > limit && (
        <div className="mt-2 text-center">
          <Button size="sm" variant="ghost" onClick={() => setLimit((l) => l + pageSize * 4)}>顯示更多（尚有 {shown.length - limit} 筆）</Button>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- company drill-down
const DrawerCtx = createContext<(code: string, asOf?: string | null) => void>(() => {});
export const useCompanyDrawer = () => useContext(DrawerCtx);

interface RawResp {
  code: string; name: string; industry: string; as_of: string | null;
  fields: Record<string, { name: string; unit: string }>;
  annual: ({ label: string; absent?: boolean } & Record<string, number | null | string | boolean | undefined>)[];
  available_on: Record<string, string>;
}

const RAW_SHOWN = ["revenue", "gross_profit", "operating_income", "net_income", "total_assets", "total_liabilities", "equity",
  "current_assets", "current_liabilities", "operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "cash",
  "shares_outstanding", "eps", "cash_dividend_per_share"];

function CompanyDrawer({ code, asOf, onClose }: { code: string; asOf: string | null; onClose: () => void }) {
  const { data, error } = useApi<RawResp>(`/api/lab/companies/${code}/raw${asOf ? `?as_of=${asOf}` : ""}`);
  const fields = data ? RAW_SHOWN.filter((f) => data.fields[f]) : [];
  const rows = (data?.annual.slice(-6) ?? []).reverse(); // newest first
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/20" onClick={onClose}>
      <aside className="h-full w-full max-w-[720px] overflow-y-auto border-l border-line bg-surface p-6 shadow-xl" onClick={(e) => e.stopPropagation()}
        role="dialog" aria-label="企業原始財報">
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <div className="text-xs text-ink-3">原始財報（年度）</div>
            <h2 className="text-[20px] font-semibold">{data ? `${data.code} ${data.name}` : code}</h2>
            {data && <div className="mt-1 text-[13px] text-ink-3">{data.industry}{asOf && `・以 ${asOf} 當時可取得的財報為準`}</div>}
          </div>
          <div className="flex items-center gap-1">
            <Link href={`/companies/${code}`} className="rounded-lg px-3 py-1.5 text-[13px] text-ink-2 hover:bg-well">企業頁</Link>
            <Button size="sm" variant="ghost" onClick={onClose} aria-label="關閉"><X className="h-4 w-4" /></Button>
          </div>
        </div>
        {error && <ErrorBox>{error}</ErrorBox>}
        {!data && !error && <div className="text-[13px] text-ink-3">載入中…</div>}
        {data && (
          <div className="overflow-x-auto rounded-lg border border-line">
            <table className="w-full text-[12.5px]">
              <thead>
                <tr>
                  <Th>項目</Th>
                  {rows.map((r) => <Th key={r.label} className="text-right">{r.label}<div className="text-[10.5px] font-normal">公告期限 {data.available_on[r.label] ?? "—"}</div></Th>)}
                </tr>
              </thead>
              <tbody>
                {fields.map((f) => (
                  <tr key={f}>
                    <Td className="whitespace-nowrap py-1.5 text-ink-2">{data.fields[f].name}<span className="ml-1 text-[11px] text-ink-3">{data.fields[f].unit}</span></Td>
                    {rows.map((r) => {
                      const v = r[f];
                      return <Td key={r.label} className="tabular py-1.5 text-right">{r.absent ? <span className="text-ink-3">未申報</span> : typeof v === "number" ? (data.fields[f].unit === "元" ? v.toFixed(2) : Math.round(v).toLocaleString("zh-TW")) : <span className="text-ink-3">—</span>}</Td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-3 text-xs text-ink-3">「—」代表 FinMind 未提供該欄位，不代表數值為 0。</p>
      </aside>
    </div>
  );
}

export function CompanyDrawerProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState<{ code: string; asOf: string | null } | null>(null);
  return (
    <DrawerCtx.Provider value={(code, asOf) => setOpen({ code, asOf: asOf ?? null })}>
      {children}
      {open && <CompanyDrawer key={`${open.code}-${open.asOf}`} code={open.code} asOf={open.asOf} onClose={() => setOpen(null)} />}
    </DrawerCtx.Provider>
  );
}

export function CompanyLink({ code, name, asOf }: { code: string; name?: string; asOf?: string | null }) {
  const open = useCompanyDrawer();
  return (
    <button type="button" className="whitespace-nowrap text-left underline decoration-line-strong underline-offset-2 hover:decoration-ink"
      onClick={(e) => { e.stopPropagation(); open(code, asOf); }}>
      <span className="tabular text-ink-3">{code}</span> {name}
    </button>
  );
}

// ---------------------------------------------------------------- notes, definitions, exports
export const DEFINITIONS: Record<string, string> = {
  total_return: "總報酬 = 期末投資組合價值 ÷ 期初投入資金 − 1（含已入帳現金股利，扣除買賣手續費與證交稅）。",
  annualized: "年化報酬 = (1 + 總報酬)^(365.25 ÷ 持有天數) − 1。持有期間少於 1 年時，年化數字會放大短期波動，僅供參考。",
  mdd: "最大回撤 = 期間內投資組合價值從前高點下跌的最大幅度（以每日價值計算，含股利）。",
  volatility: "波動率 = 每日報酬標準差 × √252（年化）。",
  sharpe: "Sharpe = (年化報酬 − 無風險利率) ÷ 年化波動率。",
  spearman: "Spearman ρ：兩個排序的等級相關（−1 到 1）。p 值為雙尾檢定；n 太小（< 5）時不計算。相關不代表因果。",
  kendall: "Kendall τ：兩個排名中「順序一致的配對比例 − 不一致比例」。",
  kruskal: "Kruskal–Wallis：檢定高／中／低分組的報酬分布是否相同（不假設常態）。",
  mannwhitney: "Mann–Whitney U：檢定高分組與低分組的報酬分布是否不同（雙尾）。",
  jaccard: "Jaccard 相似度 = 兩個名單的交集數 ÷ 聯集數（1 = 完全相同，0 = 完全不同）。",
  top_overlap: "前 N 名重疊率 = 調整後前 N 名中，仍在原本前 N 名的比例。",
  rank_std: "排名標準差：蒙地卡羅模擬中，企業排名的標準差；越小代表排名對權重越不敏感。",
  top_freq: "前 N 名出現頻率：模擬中企業進入前 N 名的次數比例。",
  pass_rate: "通過率 = 條件判定為「符合」的企業數 ÷ 評估企業數；資料不足另計，不算未通過。",
};

export function Definitions({ keys }: { keys: (keyof typeof DEFINITIONS)[] }) {
  return (
    <details className="group rounded-lg border border-line px-4 py-2.5 text-[13px]">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 font-medium text-ink-2">
        <ChevronDown className="h-4 w-4 transition-transform group-open:rotate-180" />指標定義
      </summary>
      <dl className="mt-2 space-y-1.5 text-ink-2">
        {keys.map((k) => <dd key={k}>{DEFINITIONS[k]}</dd>)}
      </dl>
    </details>
  );
}

export function MethodNotes({ meta, open }: { meta: ExperimentMeta; open?: boolean }) {
  return (
    <details open={open} className="group rounded-lg border border-line px-4 py-2.5 text-[13px]">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 font-medium text-ink-2">
        <ChevronDown className="h-4 w-4 transition-transform group-open:rotate-180" />計算方法與資料限制
      </summary>
      <div className="mt-2 grid gap-4 md:grid-cols-2">
        <div>
          <div className="mb-1 text-xs font-medium text-ink-3">方法</div>
          <ul className="list-disc space-y-1 pl-5 text-ink-2">{meta.methods.map((m) => <li key={m}>{m}</li>)}</ul>
        </div>
        <div>
          <div className="mb-1 text-xs font-medium text-ink-3">限制</div>
          <ul className="list-disc space-y-1 pl-5 text-ink-2">{meta.limitations.map((m) => <li key={m}>{m}</li>)}</ul>
          <div className="mt-2 text-xs text-ink-3">資料：{meta.data_source_label}・{meta.company_count.toLocaleString()} 家・年度 {meta.annual_range ?? "—"}</div>
        </div>
      </div>
    </details>
  );
}

export function ExportBar({ exp }: { exp: Experiment }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[13px]">
      <span className="mr-1 text-xs text-ink-3">匯出</span>
      <a className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well" href={exportUrl(exp.id, "md")}>
        <FileText className="h-3.5 w-3.5" />報告 Markdown
      </a>
      <a className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well" href={exportUrl(exp.id, "json")}>
        <FileJson className="h-3.5 w-3.5" />完整 JSON
      </a>
      {exp.kind === "industry" && (
        <>
          <a className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well" href={exportUrl(exp.id, "panel")}
            title="長格式：每列＝一個期間 × 產業 × 企業 × 策略或指標；含原始值、方向、可否評估、排除原因、同業百分位、五分位、是否入選與後續 ROE／ROA／報酬。實驗執行時產生並保存">
            <Download className="h-3.5 w-3.5" />逐家資料 CSV（長格式）
          </a>
          <a className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well" href={exportUrl(exp.id, "panel_columns")}
            title="每個欄位的說明，以及屬於選股日可得、後續觀察或研究設定">
            <FileText className="h-3.5 w-3.5" />欄位說明
          </a>
        </>
      )}
      {(exp.kind === "backtest" || exp.kind === "compare") && (
        <>
          <a className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well" href={exportUrl(exp.id, "panel")}
            title="整個評估母體，每列一家企業 × 一個選股期間；含選股日特徵、各策略判定與後續結果，缺值留空。依實驗紀錄的設定重新計算，約需數秒至數十秒">
            <Download className="h-3.5 w-3.5" />逐家資料 CSV
          </a>
          <a className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well" href={exportUrl(exp.id, "panel_columns")}
            title="每個欄位的說明、單位，以及屬於選股日可得或後續觀察">
            <FileText className="h-3.5 w-3.5" />欄位說明
          </a>
        </>
      )}
      {exp.tables.map((t) => (
        <a key={t} className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well" href={exportUrl(exp.id, "csv", t)}>
          <Download className="h-3.5 w-3.5" />CSV：{TABLE_LABEL[t] ?? t}
        </a>
      ))}
    </div>
  );
}

const TABLE_LABEL: Record<string, string> = {
  selected: "入選企業", summary: "各期摘要", population: "評分與報酬", strategies: "策略比較", variants: "條件變體",
  base_ranking: "原始排名", monte_carlo: "蒙地卡羅", one_at_a_time: "單一權重調整", companies: "企業", artificial: "人為缺失",
  matrix: "產業策略比較矩陣", effectiveness: "全樣本有效性", quintiles: "五分位分析", portfolio: "投資組合（各年度）",
  conditions: "A–E 條件分析", coverage: "資料覆蓋率",
};

export function ResultHeader({ exp, children }: { exp: Experiment; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
      <div>
        <div className="text-[16px] font-semibold">{exp.name}</div>
        <div className="mt-0.5 text-xs text-ink-3">
          實驗 #{exp.id}・{new Date(exp.created_at).toLocaleString("zh-TW")}・耗時 {exp.duration_s ?? "—"} 秒
          {exp.seed !== null && `・隨機種子 ${exp.seed}`}・{exp.meta.data_source_label}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}<ExportBar exp={exp} /></div>
    </div>
  );
}

// ---------------------------------------------------------------- form pieces
export function MultiPick({ options, value, onChange, placeholder }:
  { options: string[]; value: string[]; onChange: (v: string[]) => void; placeholder: string }) {
  return (
    <details className="relative">
      <summary className="flex h-9 cursor-pointer list-none items-center justify-between gap-2 rounded-lg bg-glass-2 px-3 text-[14px] shadow-[inset_0_0_0_1px_var(--color-line-strong)]">
        <span className={cn("truncate", !value.length && "text-ink-3")}>{value.length ? value.join("、") : placeholder}</span>
        <ChevronDown className="h-4 w-4 shrink-0 text-ink-3" />
      </summary>
      <div className="pop absolute z-30 mt-1 max-h-72 w-72 overflow-y-auto rounded-lg p-2">
        <button type="button" className="mb-1 w-full rounded-md px-2 py-1 text-left text-xs text-ink-3 hover:bg-well" onClick={() => onChange([])}>清除（全部）</button>
        {options.map((o) => (
          <label key={o} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-[13px] hover:bg-well">
            <input type="checkbox" checked={value.includes(o)} onChange={(e) => onChange(e.target.checked ? [...value, o] : value.filter((x) => x !== o))} />
            {o}
          </label>
        ))}
      </div>
    </details>
  );
}

export function refKey(r: StrategyRef) {
  return r.baseline ? `b:${r.baseline}` : r.strategy_id ? `s:${r.strategy_id}` : "";
}
export function keyRef(k: string): StrategyRef {
  return k.startsWith("b:") ? { baseline: k.slice(2) } : { strategy_id: Number(k.slice(2)) };
}

export function StrategySelect({ meta, value, onChange, allowBaseline = true, label = "策略" }:
  { meta: LabMeta; value: StrategyRef; onChange: (r: StrategyRef) => void; allowBaseline?: boolean; label?: string }) {
  const key = refKey(value);
  const presets = meta.baselines.filter((b) => b.kind === "metric_rank");
  const custom = isMetricKey(value.baseline) && !presets.some((b) => b.key === value.baseline);
  return (
    <>
      <Field label={label}>
        <Select value={custom ? "custom-metric" : key} onChange={(e) => {
          const v = e.target.value;
          if (v === "custom-metric") {
            const m = meta.rank_metrics?.[0];
            if (m) onChange({ baseline: metricKeyFor(m) });
          } else onChange(keyRef(v));
        }}>
          <optgroup label="我的策略">
            {meta.strategies.map((s) => <option key={s.id} value={`s:${s.id}`}>{s.name}（v{s.version}）</option>)}
          </optgroup>
          {allowBaseline && (
            <>
              <optgroup label="學術基準">
                {meta.baselines.filter((b) => b.kind !== "metric_rank").map((b) => <option key={b.key} value={`b:${b.key}`}>{b.name}</option>)}
              </optgroup>
              <optgroup label="單一指標排名（基準）">
                {presets.map((b) => <option key={b.key} value={`b:${b.key}`}>{b.name}</option>)}
                {!!meta.rank_metrics?.length && <option value="custom-metric">其他財務指標排名…</option>}
              </optgroup>
            </>
          )}
        </Select>
      </Field>
      {allowBaseline && custom && value.baseline && (
        <MetricRankPicker meta={meta} value={value.baseline} onChange={(k) => onChange({ baseline: k })} />
      )}
    </>
  );
}

/** Metric + direction for a single-metric ranking baseline key ("metric:<metric>:<desc|asc>"). */
export function MetricRankPicker({ meta, value, onChange }: { meta: LabMeta; value: string; onChange: (key: string) => void }) {
  const [, metric, dir] = value.split(":");
  const groups = [...new Set((meta.rank_metrics ?? []).map((m) => m.category))];
  return (
    <>
      <Field label="排名指標" hint="使用選股日當時可取得的最新年報數值">
        <Select value={metric} onChange={(e) => {
          const m = meta.rank_metrics?.find((x) => x.key === e.target.value);
          if (m) onChange(metricKeyFor(m));
        }}>
          {groups.map((g) => (
            <optgroup key={g} label={g}>
              {(meta.rank_metrics ?? []).filter((m) => m.category === g).map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}
            </optgroup>
          ))}
        </Select>
      </Field>
      <Field label="排序方向" hint={dir ? undefined : "此指標沒有預設方向（不預設越高或越低越好），請自行選擇"}>
        <Select value={dir} onChange={(e) => onChange(`metric:${metric}:${e.target.value}`)}>
          {!dir && <option value="" disabled>請選擇方向</option>}
          <option value="desc">由高至低</option>
          <option value="asc">由低至高</option>
        </Select>
      </Field>
    </>
  );
}

export interface SelectionValue {
  mode: "full" | "pass" | "score" | "top_n" | "top_pct"; threshold?: number | null; top_n?: number | null; piotroski_min: number;
  require_complete?: boolean; top_pct?: number | null;
}

export function SelectionFields({ value, onChange, piotroski, rank }:
  { value: SelectionValue; onChange: (v: SelectionValue) => void; piotroski?: boolean; rank?: boolean }) {
  return (
    <>
      <Field label="入選方式">
        <Select value={value.mode} onChange={(e) => onChange({ ...value, mode: e.target.value as SelectionValue["mode"] })}>
          <option value="full">完全符合所有條件</option>
          <option value="pass">通過硬性條件（完全＋部分符合）</option>
          <option value="score">分數 ≥ 門檻</option>
          <option value="top_n">分數前 N 名</option>
          <option value="top_pct">分數前 X%</option>
        </Select>
      </Field>
      {value.mode === "top_pct" && (
        <Field label="前 X%（0–100）" hint="家數 = ⌈X% × 可評估母體家數⌉，至少 1 家；不足時不補入">
          <Input type="number" min={1} max={100} step={1} value={value.top_pct ?? 20} onChange={(e) => onChange({ ...value, top_pct: Number(e.target.value) })} />
        </Field>
      )}
      {value.mode === "score" && (
        <Field label="分數門檻（0–100）">
          <Input type="number" min={0} max={100} value={value.threshold ?? 60} onChange={(e) => onChange({ ...value, threshold: Number(e.target.value) })} />
        </Field>
      )}
      {value.mode === "top_n" && (
        <Field label="前 N 名">
          <Input type="number" min={1} max={500} value={value.top_n ?? 20} onChange={(e) => onChange({ ...value, top_n: Number(e.target.value) })} />
        </Field>
      )}
      <div className="flex flex-col justify-end gap-1 pb-1 text-[13px] text-ink-2">
        <label className="flex items-center gap-2" title="缺失條件不計入評分分母，資料不完整的企業可能取得偏高的分數；勾選後只納入每一項條件都能判定的企業（缺失不會被當成 0 分）">
          <input type="checkbox" checked={!!value.require_complete} onChange={(e) => onChange({ ...value, require_complete: e.target.checked })} />
          僅納入所有條件皆可評估的企業
        </label>
        <span className="text-[12px] text-ink-3">結果會列出排除家數與原因；不適用 Piotroski 基準</span>
      </div>
      {rank && value.mode !== "top_n" && value.mode !== "top_pct" && (
        <Field label="單一指標排名取前 N 名" hint="單一指標排名一律依原始數值取前 N 名">
          <Input type="number" min={1} max={500} value={value.top_n ?? 20} onChange={(e) => onChange({ ...value, top_n: Number(e.target.value) })} />
        </Field>
      )}
      {piotroski && (
        <Field label={value.mode === "top_n" || value.mode === "top_pct" ? "Piotroski（排名模式）" : "Piotroski 入選門檻（F ≥，門檻模式）"}
          hint={value.mode === "top_n" || value.mode === "top_pct"
            ? "入選方式為「前 N 名／前 X%」：Piotroski 依 F 由高至低取同樣的家數規則，同分依股票代號由小到大；此門檻不使用"
            : "其他入選方式：九項訊號齊全且 F ≥ 門檻者全部納入"}>
          <Input type="number" min={0} max={9} value={value.piotroski_min} onChange={(e) => onChange({ ...value, piotroski_min: Number(e.target.value) })} />
        </Field>
      )}
    </>
  );
}

export interface PortfolioValue {
  capital: number; allocation: "equal" | "score"; include_fees: boolean; include_dividends: boolean; rf_pct: number;
  industries: string[]; markets: string[];
}

export function PortfolioFields({ meta, value, onChange, universeOnly }:
  { meta: LabMeta; value: PortfolioValue; onChange: (v: PortfolioValue) => void; universeOnly?: boolean }) {
  return (
    <>
      <Field label="產業（不選 = 全部）"><MultiPick options={meta.industries} value={value.industries} onChange={(industries) => onChange({ ...value, industries })} placeholder="全部產業" /></Field>
      <Field label="市場（不選 = 全部）"><MultiPick options={meta.markets} value={value.markets} onChange={(markets) => onChange({ ...value, markets })} placeholder="上市＋上櫃" /></Field>
      {!universeOnly && (
        <>
          <Field label="初始資金（元）">
            <Input type="number" min={10000} step={100000} value={value.capital} onChange={(e) => onChange({ ...value, capital: Number(e.target.value) })} />
          </Field>
          <Field label="資金配置">
            <Select value={value.allocation} onChange={(e) => onChange({ ...value, allocation: e.target.value as PortfolioValue["allocation"] })}>
              <option value="equal">等權重</option>
              <option value="score">依分數加權</option>
            </Select>
          </Field>
          <Field label="無風險利率（%／年）" hint="用於 Sharpe">
            <Input type="number" step={0.1} value={value.rf_pct} onChange={(e) => onChange({ ...value, rf_pct: Number(e.target.value) })} />
          </Field>
          <div className="flex flex-col justify-end gap-1.5 pb-1 text-[13px] text-ink-2">
            <label className="flex items-center gap-2"><input type="checkbox" checked={value.include_fees} onChange={(e) => onChange({ ...value, include_fees: e.target.checked })} />計入手續費 0.1425% 與證交稅 0.3%</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={value.include_dividends} onChange={(e) => onChange({ ...value, include_dividends: e.target.checked })} />計入現金與股票股利</label>
          </div>
        </>
      )}
    </>
  );
}

export const DEFAULT_PORTFOLIO: PortfolioValue = {
  capital: 1_000_000, allocation: "equal", include_fees: true, include_dividends: true, rf_pct: 1.5, industries: [], markets: [],
};
/** Only the portfolio keys of stored params (so copied settings never override other fields). */
export function pickPortfolio(init?: Record<string, unknown>): PortfolioValue {
  const out = { ...DEFAULT_PORTFOLIO } as Record<string, unknown>;
  for (const k of Object.keys(DEFAULT_PORTFOLIO)) if (init && init[k] !== undefined && init[k] !== null) out[k] = init[k];
  return out as unknown as PortfolioValue;
}
export const DEFAULT_SELECTION: SelectionValue = { mode: "full", threshold: 60, top_n: 20, piotroski_min: 8 };

export interface Completeness {
  enabled: boolean; applicable: boolean; universe?: number; complete?: number; excluded?: number;
  by_condition?: { id: string; label: string; count: number }[]; by_reason?: { reason: string; count: number }[];
  companies?: { code: string; name: string; missing_count: number; missing: { id: string; label: string; reason: string | null }[] }[];
}

/** Companies left out (or that would be left out) by "only companies whose every condition is evaluable". */
export function CompletenessNote({ c, asOf }: { c?: Completeness | null; asOf?: string | null }) {
  if (!c || !c.applicable || !c.universe) return null;
  const head = c.enabled
    ? <>已啟用「僅納入所有條件皆可評估的企業」：母體 {c.universe.toLocaleString()} 家中排除 <b className="font-medium text-ink">{(c.excluded ?? 0).toLocaleString()}</b> 家，納入 {(c.complete ?? 0).toLocaleString()} 家。</>
    : <>母體 {c.universe.toLocaleString()} 家中有 {(c.excluded ?? 0).toLocaleString()} 家至少一項條件無法評估（未啟用排除；其分數只以可評估的條件計算）。</>;
  return (
    <div className="rounded-lg bg-well px-4 py-2.5 text-[13px] text-ink-2">
      <div>{head}</div>
      {!!c.excluded && (
        <div className="mt-1 text-[12px] text-ink-3">
          原因：{(c.by_reason ?? []).map((r) => `${r.reason} ${r.count} 項次`).join("、")}
          {c.by_condition?.length ? <>・最常無法評估的條件：{c.by_condition.slice(0, 5).map((e) => `${e.label}（${e.count} 家）`).join("、")}</> : null}
        </div>
      )}
      {!!c.companies?.length && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-[12px] text-ink-3">{c.enabled ? "被排除的企業" : "條件不完整的企業"}（列出前 {c.companies.length} 家）</summary>
          <ul className="mt-1 max-h-64 space-y-0.5 overflow-auto text-[12px]">
            {c.companies.map((x) => (
              <li key={x.code}>
                <CompanyLink code={x.code} name={x.name} asOf={asOf} />：{x.missing.map((m) => `${m.label}（${m.reason ?? "資料不足"}）`).join("；")}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

export function Insufficient({ n, min }: { n: number; min: number }) {
  return <Badge tone="warn">入選 {n} 家，少於 {min} 家：統計結果不穩定，未補入其他企業</Badge>;
}
