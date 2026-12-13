"use client";

/**
 * Company-level views of an industry study: the company list of one item and the company × item selection matrix.
 * Everything shown comes from what the experiment stored (point-in-time values, the actual selection, returns);
 * the page never re-selects or recalculates anything.
 */
import { BarChart3, CheckCircle2, CircleDashed, Download, MinusCircle, Slash } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Badge, Empty, ErrorBox, Loading, Select, Tabs } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { num, pct } from "@/lib/lab";
import { DataTable } from "./common";

export type SelStatus = "selected" | "not_selected" | "unevaluable" | "stats_only" | "not_applicable";
export interface SelectionTarget { period: string; industry: string; item: string; scope?: "selected" | "all"; view?: "list" | "matrix" }

interface DetailRow {
  code: string; name: string | null; value: number | null; rank: number | null; rank_of: number | null;
  industry_pct_rank: number | null; status: SelStatus; status_label: string; selected: boolean | null;
  in_backtest: boolean | null; in_portfolio_pool: boolean | null; in_common_return: boolean | null;
  return_pct: number | null; return_missing_reason: string | null; reason: string | null; return_flags: string | null;
}
interface DetailResp {
  item_name: string; missing_fields: string[]; rows: DetailRow[]; rule?: string | null; not_applicable?: boolean; note?: string;
  name_note?: string; common_pool_enabled?: boolean;
  summary?: { selected: number; in_backtest: number; companies: number; evaluable: number; pool: number | null;
    portfolio_selected: number | null; portfolio_pool: number | null; portfolio_invested: number | null; selects: boolean;
    consistent: boolean };
}
interface MatrixCell { status: SelStatus; status_label: string; value?: number | null; rank?: number | null; reason?: string | null;
  in_backtest?: boolean | null; industry_pct_rank?: number | null }
interface MatrixCol { key: string; name: string; kind: string; applicable: boolean; selects: boolean; rule: string | null;
  portfolio_selected: number | null; portfolio_pool: number | null; matrix_selected: number }
interface MatrixResp { missing_fields: string[]; items: MatrixCol[]; companies?: number;
  rows: { code: string; name: string | null; n_selected: number; cells: Record<string, MatrixCell>; return_pct: number | null; return_flags: string | null }[] }

/** Status is never colour-alone: icon + text + tone. */
const STATUS_UI: Record<SelStatus, { icon: ReactNode; label: string; tone: "good" | "neutral" | "warn" | "outline" }> = {
  selected: { icon: <CheckCircle2 className="h-3 w-3" />, label: "入選", tone: "good" },
  not_selected: { icon: <MinusCircle className="h-3 w-3" />, label: "未入選", tone: "neutral" },
  unevaluable: { icon: <CircleDashed className="h-3 w-3" />, label: "無法評估", tone: "warn" },
  stats_only: { icon: <BarChart3 className="h-3 w-3" />, label: "僅統計分析", tone: "outline" },
  not_applicable: { icon: <Slash className="h-3 w-3" />, label: "不適用", tone: "outline" },
};
export function SelStatusBadge({ s }: { s: SelStatus }) {
  const m = STATUS_UI[s];
  return <Badge tone={m.tone}>{m.icon}{m.label}</Badge>;
}

const yesNo = (v: boolean | null | undefined) => (v === null || v === undefined ? "—" : v ? "是" : "否");
const q = (o: Record<string, string | boolean | undefined>) =>
  Object.entries(o).filter(([, v]) => v !== undefined).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

function CompanyCell({ code, name }: { code: string; name: string | null }) {
  return (
    <Link href={`/companies/${code}`} className="whitespace-nowrap underline decoration-line-strong underline-offset-2 hover:decoration-ink">
      <span className="tabular text-ink-3">{code}</span> {name ?? ""}
    </Link>
  );
}

function Missing({ fields }: { fields: string[] }) {
  return (
    <ErrorBox>
      這個實驗沒有保存企業明細需要的欄位：{fields.join("、")}。為避免以目前資料補算冒充歷史結果，這裡不顯示明細；需要時請重新執行實驗（會建立新的實驗紀錄）。
    </ErrorBox>
  );
}

function DownloadLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[12.5px] text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-well">
      <Download className="h-3.5 w-3.5" />{children}
    </a>
  );
}

// ---------------------------------------------------------------- company list of one item
function SelectionList({ base, period, industry, item, scope, onScope }:
  { base: string; period: string; industry: string; item: string; scope: "selected" | "all"; onScope: (s: "selected" | "all") => void }) {
  const query = q({ period, industry, item, scope });
  const { data, error, loading } = useApi<DetailResp>(`${base}/selection?${query}`);
  if (error) return <ErrorBox>{String(error)}</ErrorBox>;
  if (!data) return loading ? <Loading /> : null;
  if (data.missing_fields.length) return <Missing fields={data.missing_fields} />;
  if (data.not_applicable) return <Empty>{data.note}</Empty>;
  const s = data.summary!;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-ink-2">
        {s.selects ? <>
          <Badge tone="accent">入選 {s.selected} 家</Badge>
          <span>選股母體 {s.portfolio_pool ?? "—"} 家・實際納入回測 {s.in_backtest} 家</span>
          <span className="text-ink-3">選股規則：{data.rule ?? "—"}</span>
          {s.consistent
            ? <Badge tone="good"><CheckCircle2 className="h-3 w-3" />與投資組合結果一致</Badge>
            : <Badge tone="warn"><CircleDashed className="h-3 w-3" />與投資組合結果不一致</Badge>}
        </> : <SelStatusBadge s="stats_only" />}
        <span className="ml-auto flex items-center gap-2">
          <Tabs small value={scope} onChange={onScope} items={[{ value: "selected", label: "入選企業" }, { value: "all", label: "全部企業" }]} />
          <DownloadLink href={`${base}/selection?${query}&format=csv`}>CSV（目前篩選）</DownloadLink>
        </span>
      </div>
      <DataTable rows={data.rows} rowKey={(x) => x.code} pageSize={50} search={(x) => `${x.code} ${x.name ?? ""}`}
        initialSort={{ key: "rank", dir: "asc" }}
        empty={scope === "selected" ? (s.selects ? "這一期沒有入選企業" : "此項目不選股，請切換到「全部企業」查看統計資料") : "沒有企業"}
        cols={[
          { key: "co", label: "企業", value: (x) => x.code, render: (x) => <CompanyCell code={x.code} name={x.name} /> },
          { key: "v", label: data.rows[0] && /^s\d+$/.test(item) ? "策略分數" : item === "piotroski" ? "F-Score" : "指標原始值",
            align: "right", value: (x) => x.value, render: (x) => num(x.value, item === "piotroski" ? 0 : 2) },
          { key: "rank", label: "產業內排名", align: "right", value: (x) => x.rank,
            title: "依此項目的排序方向（同值同名次）；不設方向的指標沒有排名，另列百分位",
            render: (x) => x.rank !== null ? `${x.rank}／${x.rank_of}` : x.industry_pct_rank !== null ? <span className="text-ink-3">百分位 {num(x.industry_pct_rank, 0)}</span> : "—" },
          { key: "st", label: "狀態", value: (x) => x.status_label, render: (x) => <SelStatusBadge s={x.status} /> },
          { key: "bt", label: "納入回測", value: (x) => yesNo(x.in_backtest), render: (x) => yesNo(x.in_backtest) },
          { key: "cm", label: "共同有效樣本", title: "是否在「後續報酬」共同有效樣本（所有可分析項目與報酬都有值）",
            value: (x) => yesNo(x.in_common_return), render: (x) => yesNo(x.in_common_return) },
          { key: "ret", label: "後續報酬", align: "right", value: (x) => x.return_pct,
            render: (x) => x.return_pct !== null ? pct(x.return_pct) : <span className="text-xs text-ink-3" title={x.return_missing_reason ?? undefined}>—</span> },
          { key: "why", label: "原因", value: (x) => x.reason, render: (x) => <span className="text-xs text-ink-3">{x.reason ?? ""}</span> },
          { key: "fl", label: "警示", value: (x) => x.return_flags,
            render: (x) => x.return_flags ? <Badge tone="warn"><CircleDashed className="h-3 w-3" />{x.return_flags}</Badge> : "" },
        ]} />
      <p className="text-xs text-ink-3">數值、排名、入選與報酬皆為實驗執行時保存的選股日（PIT）結果，之後的資料更新不會改變。{data.name_note?.split("；")[0]}。</p>
    </div>
  );
}

// ---------------------------------------------------------------- company × item matrix
function SelectionMatrix({ base, period, industry, onItem }:
  { base: string; period: string; industry: string; onItem: (k: string) => void }) {
  const [only, setOnly] = useState(true);
  const [cell, setCell] = useState<{ code: string; key: string } | null>(null);
  const query = q({ period, industry, only_selected: only });
  const { data, error, loading } = useApi<MatrixResp>(`${base}/selection-matrix?${query}`);
  if (error) return <ErrorBox>{String(error)}</ErrorBox>;
  if (!data) return loading ? <Loading /> : null;
  if (data.missing_fields.length) return <Missing fields={data.missing_fields} />;
  const cols = data.items;
  const picked = cell && data.rows.find((r) => r.code === cell.code);
  const pc = picked?.cells[cell!.key];
  const pcol = cols.find((c) => c.key === cell?.key);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-ink-2">
        <Tabs small value={only ? "sel" : "all"} onChange={(v) => setOnly(v === "sel")}
          items={[{ value: "sel", label: "至少被一個項目選中" }, { value: "all", label: "全部企業" }]} />
        <span className="text-ink-3">{data.rows.length} 家（產業共 {data.companies ?? "—"} 家）・點欄名看該項目名單，點儲存格看細節</span>
        <span className="ml-auto"><DownloadLink href={`${base}/selection-matrix?${query}&format=csv`}>CSV（入選矩陣）</DownloadLink></span>
      </div>
      <div className="flex flex-wrap gap-1.5 text-[11.5px]">{(Object.keys(STATUS_UI) as SelStatus[]).map((s) => <SelStatusBadge key={s} s={s} />)}</div>
      <div className="max-h-[560px] overflow-auto rounded-lg border border-line">
        <table className="w-full text-[12.5px]">
          <thead className="sticky top-0 z-10 bg-glass-2">
            <tr className="text-left text-ink-3">
              <th className="sticky left-0 z-20 bg-glass-2 px-3 py-2 font-medium">企業</th>
              <th className="whitespace-nowrap px-2 py-2 text-right font-medium">入選數</th>
              {cols.map((c) => (
                <th key={c.key} className="px-2 py-2 font-medium">
                  <button type="button" onClick={() => onItem(c.key)} disabled={!c.applicable}
                    title={c.applicable ? `${c.rule ?? "不選股"}・入選 ${c.portfolio_selected ?? "—"}／母體 ${c.portfolio_pool ?? "—"}` : "不適用於該產業"}
                    className="whitespace-nowrap underline decoration-line-strong underline-offset-2 hover:decoration-ink disabled:no-underline disabled:opacity-60">
                    {c.name}
                  </button>
                  <div className="tabular text-[11px] font-normal">{c.applicable ? (c.selects ? `${c.matrix_selected} 家` : "不選股") : "不適用"}</div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.code} className="border-t border-line hover:bg-well/60">
                <td className="sticky left-0 bg-glass-2 px-3 py-1.5"><CompanyCell code={r.code} name={r.name} /></td>
                <td className="tabular px-2 py-1.5 text-right">{r.n_selected}</td>
                {cols.map((c) => {
                  const x = r.cells[c.key];
                  const on = cell?.code === r.code && cell.key === c.key;
                  return (
                    <td key={c.key} className="px-2 py-1.5">
                      <button type="button" onClick={() => setCell(on ? null : { code: r.code, key: c.key })}
                        className={on ? "rounded-full ring-2 ring-accent" : undefined} title={x.reason ?? undefined}>
                        <SelStatusBadge s={x.status} />
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
            {data.rows.length === 0 && <tr><td colSpan={cols.length + 2} className="py-6 text-center text-ink-3">沒有企業被任何項目選中</td></tr>}
          </tbody>
        </table>
      </div>
      {picked && pc && pcol && (
        <div className="rounded-lg bg-well px-4 py-3 text-[12.5px] text-ink-2">
          <div className="mb-1 flex flex-wrap items-center gap-2 font-medium text-ink">
            <CompanyCell code={picked.code} name={picked.name} /> × {pcol.name} <SelStatusBadge s={pc.status} />
          </div>
          <div className="grid gap-x-6 gap-y-0.5 sm:grid-cols-2">
            <span>{pcol.kind === "rules" ? "策略分數" : pcol.kind === "piotroski" ? "F-Score" : "指標原始值"}：{num(pc.value ?? null, pcol.kind === "piotroski" ? 0 : 2)}</span>
            <span>產業內排名：{pc.rank ?? "—"}{pc.industry_pct_rank != null && `（百分位 ${num(pc.industry_pct_rank, 0)}）`}</span>
            <span>選股規則：{pcol.rule ?? "不選股"}</span>
            <span>納入回測：{yesNo(pc.in_backtest)}</span>
            <span>後續報酬：{pct(picked.return_pct)}</span>
            {pc.reason && <span className="sm:col-span-2">原因：{pc.reason}</span>}
            {picked.return_flags && <span className="sm:col-span-2">警示：{picked.return_flags}</span>}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- card body: shared filters + two views
export function IndustrySelection({ expId, periods, industries, items, perIndustry, target, onTarget, sharedPlace }: {
  expId: number; periods: { start: string; end: string }[]; industries: { key: string; name: string }[];
  items: Record<string, { name: string; condition_only?: boolean }>; perIndustry: Record<string, string[]>;
  target: SelectionTarget; onTarget: (t: SelectionTarget) => void;
  /** period and industry are chosen by the page's shared filter bar */
  sharedPlace?: boolean;
}) {
  const base = `/api/lab/experiments/${expId}/industry`;
  const keys = Object.keys(items).filter((k) => !items[k].condition_only);
  const set = (p: Partial<SelectionTarget>) => onTarget({ ...target, ...p });
  const view = target.view ?? "list";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {!sharedPlace && <>
          <Select className="w-60" value={target.period} onChange={(e) => set({ period: e.target.value })}>
            {periods.map((p) => <option key={p.start} value={p.start}>{p.start} → {p.end}</option>)}
          </Select>
          <Select className="w-52" value={target.industry} onChange={(e) => set({ industry: e.target.value })}>
            {industries.map((i) => <option key={i.key} value={i.key}>{i.name}</option>)}
          </Select>
        </>}
        {view === "list" && (
          <Select className="w-64" value={target.item} onChange={(e) => set({ item: e.target.value })}>
            {keys.map((k) => (
              <option key={k} value={k}>{items[k].name}{(perIndustry[target.industry] ?? []).includes(k) ? "" : "（不適用於此產業）"}</option>
            ))}
          </Select>
        )}
        <span className="ml-auto">
          <Tabs small value={view} onChange={(v) => set({ view: v })} items={[{ value: "list", label: "企業明細" }, { value: "matrix", label: "跨項目入選矩陣" }]} />
        </span>
      </div>
      {view === "list"
        ? <SelectionList key={`${target.period}-${target.industry}-${target.item}`} base={base} period={target.period} industry={target.industry}
            item={target.item} scope={target.scope ?? "selected"} onScope={(s) => set({ scope: s })} />
        : <SelectionMatrix key={`${target.period}-${target.industry}`} base={base} period={target.period} industry={target.industry}
            onItem={(k) => set({ item: k, view: "list", scope: "all" })} />}
    </div>
  );
}
