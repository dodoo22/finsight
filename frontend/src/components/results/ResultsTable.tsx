"use client";

import { Bookmark, BookmarkCheck, ChevronDown, ChevronRight, Columns3, ShoppingCart } from "lucide-react";
import Link from "next/link";
import { Fragment, useMemo, useState } from "react";
import { QuickBuy } from "@/components/paper/QuickBuy";
import { Badge, Button, cn, Input, RiskBadge, Select, StatusBadge, Tabs, Td, Th } from "@/components/ui";
import { del, post } from "@/lib/api";
import { fmt } from "@/lib/format";
import { MAX_COMPARE, useCompare } from "@/lib/providers";
import type { Classification } from "@/lib/types";

// Works for both live screen results and stored run results (compact condition form).
export interface ResultRow {
  rank?: number; code: string; name: string; industry: string; market: string;
  classification: Classification; score: number | null; score_coverage: number; low_confidence: boolean;
  passed: number; failed: number; missing: number; total: number; match_ratio: number | null;
  key_metrics: Record<string, number | null>;
  risk_flags: { level: string; message: string }[];
  conditions: { id: string; label: string; type: string; status: string; left_value?: number | null; unit?: string | null;
                reason?: string | null; left?: { value: number | null; unit: string | null; reason: string | null } }[];
}

const COLS: { key: string; label: string; unit: string; get: (r: ResultRow) => number | null }[] = [
  { key: "roe", label: "ROE", unit: "percent", get: (r) => r.key_metrics.roe },
  { key: "revenue_growth", label: "營收成長", unit: "percent", get: (r) => r.key_metrics.revenue_growth },
  { key: "gross_margin", label: "毛利率", unit: "percent", get: (r) => r.key_metrics.gross_margin },
  { key: "debt_ratio", label: "負債比", unit: "percent", get: (r) => r.key_metrics.debt_ratio },
  { key: "pe", label: "本益比", unit: "times", get: (r) => r.key_metrics.pe },
  { key: "dividend_yield", label: "殖利率", unit: "percent", get: (r) => r.key_metrics.dividend_yield },
];

export function ResultsTable({ rows, watchlist, onWatchChange, strategyParam, runId }: {
  rows: ResultRow[]; watchlist: Set<string>; onWatchChange?: () => void; strategyParam?: string;
  /** stored run: enables 模擬買入 per row, and the trade remembers this run */
  runId?: number;
}) {
  const [tab, setTab] = useState<"all" | Classification>("all");
  const [q, setQ] = useState("");
  const [industry, setIndustry] = useState("");
  const [sort, setSort] = useState<{ key: string; dir: "asc" | "desc" } | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [buying, setBuying] = useState<string | null>(null);
  const compare = useCompare();

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: rows.length, full: 0, partial: 0, insufficient: 0, fail: 0 };
    for (const r of rows) c[r.classification] += 1;
    return c;
  }, [rows]);
  const industries = useMemo(() => [...new Set(rows.map((r) => r.industry))].sort(), [rows]);

  const shown = useMemo(() => {
    let out = rows.filter((r) => (tab === "all" || r.classification === tab)
      && (!industry || r.industry === industry)
      && (!q || r.code.toLowerCase().includes(q.toLowerCase()) || r.name.includes(q)));
    if (sort) {
      const col = COLS.find((c) => c.key === sort.key);
      const get = (r: ResultRow): number | null => sort.key === "score" ? r.score : sort.key === "match" ? r.match_ratio
        : sort.key === "risk" ? r.risk_flags.length : col ? col.get(r) : null;
      out = [...out].sort((a, b) => {
        const va = get(a), vb = get(b);
        if (va === null && vb === null) return 0;
        if (va === null) return 1;
        if (vb === null) return -1;
        return sort.dir === "asc" ? va - vb : vb - va;
      });
    }
    return out;
  }, [rows, tab, industry, q, sort]);

  const toggleSort = (key: string) => setSort((s) => (s?.key === key ? (s.dir === "desc" ? { key, dir: "asc" } : null) : { key, dir: "desc" }));
  const sortedFor = (key: string) => (sort?.key === key ? sort.dir : null);

  async function toggleWatch(code: string) {
    if (watchlist.has(code)) await del(`/api/watchlist/${code}`);
    else await post("/api/watchlist", { code });
    onWatchChange?.();
  }

  return (
    <div className="rounded-xl border border-line bg-glass-2">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2.5">
        <Tabs value={tab} onChange={setTab} items={[
          { value: "all", label: `全部 ${counts.all}` },
          { value: "full", label: `完全符合 ${counts.full}` },
          { value: "partial", label: `部分符合 ${counts.partial}` },
          { value: "insufficient", label: `資料不足 ${counts.insufficient}` },
          { value: "fail", label: `不符合 ${counts.fail}` },
        ]} />
        <Select value={industry} onChange={(e) => setIndustry(e.target.value)} className="w-36">
          <option value="">全部產業</option>
          {industries.map((i) => <option key={i} value={i}>{i}</option>)}
        </Select>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜尋代號或名稱" className="w-44" />
        <span className="ml-auto text-xs text-ink-3">顯示 {shown.length} 家・點欄位標題排序</span>
      </div>
      <div className="max-h-[calc(100vh-260px)] overflow-auto">
        <table className="w-full border-collapse text-[14px]">
          <thead>
            <tr>
              <Th className="w-8" />
              <Th>#</Th>
              <Th>公司</Th>
              <Th>判定</Th>
              <Th onClick={() => toggleSort("score")} sorted={sortedFor("score")} className="text-right">個人化評分</Th>
              <Th onClick={() => toggleSort("match")} sorted={sortedFor("match")} className="text-right">條件符合</Th>
              {COLS.map((c) => <Th key={c.key} onClick={() => toggleSort(c.key)} sorted={sortedFor(c.key)} className="text-right">{c.label}</Th>)}
              <Th onClick={() => toggleSort("risk")} sorted={sortedFor("risk")}>財務風險</Th>
              <Th className="text-right">操作</Th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const isOpen = open.has(r.code);
              return (
                <Fragment key={r.code}>
                  <tr className={cn("hover:bg-well/70", isOpen && "bg-well/70")}>
                    <Td>
                      <button onClick={() => setOpen((s) => { const n = new Set(s); if (n.has(r.code)) n.delete(r.code); else n.add(r.code); return n; })}
                        className="text-ink-3 hover:text-ink" title="展開條件明細">
                        {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                      </button>
                    </Td>
                    <Td className="tabular text-ink-3">{r.rank}</Td>
                    <Td className="whitespace-nowrap">
                      <Link href={`/companies/${r.code}${strategyParam ?? ""}`} className="font-medium hover:text-accent">
                        <span className="tabular text-ink-3">{r.code}</span> {r.name}
                      </Link>
                      <div className="text-[12px] text-ink-3">{r.industry}・{r.market}</div>
                    </Td>
                    <Td><StatusBadge status={r.classification} /></Td>
                    <Td className="tabular text-right">
                      <span className="font-semibold">{r.score?.toFixed(1) ?? "—"}</span>
                      {r.low_confidence && <div className="text-[11.5px] text-warn-ink">可信度低</div>}
                    </Td>
                    <Td className="tabular text-right">
                      {r.passed}/{r.total}
                      {r.missing > 0 && <div className="text-[11.5px] text-warn-ink">{r.missing} 項資料不足</div>}
                    </Td>
                    {COLS.map((c) => <Td key={c.key} className="tabular text-right">{fmt(c.get(r), c.unit)}</Td>)}
                    <Td>
                      {r.risk_flags.length === 0 ? <span className="text-xs text-ink-3">—</span> : (
                        <span title={r.risk_flags.map((f) => f.message).join("\n")}>
                          <RiskBadge level={r.risk_flags.some((f) => f.level === "high") ? "high" : "medium"}>{r.risk_flags.length} 項</RiskBadge>
                        </span>
                      )}
                    </Td>
                    <Td className="text-right">
                      <div className="flex justify-end gap-1">
                        <Link href={`/companies/${r.code}${strategyParam ?? ""}`}><Button size="sm">詳細分析</Button></Link>
                        {runId !== undefined && (
                          <Button size="sm" variant={buying === r.code ? "primary" : "secondary"} onClick={() => setBuying(buying === r.code ? null : r.code)}
                            title="以最新收盤價模擬買入，加入模擬持股">
                            <ShoppingCart className="h-3.5 w-3.5" />模擬買入
                          </Button>
                        )}
                        <Button size="sm" variant="ghost" onClick={() => toggleWatch(r.code)} title={watchlist.has(r.code) ? "取消收藏" : "收藏"}>
                          {watchlist.has(r.code) ? <BookmarkCheck className="h-3.5 w-3.5 text-accent" /> : <Bookmark className="h-3.5 w-3.5" />}
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => compare.toggle(r.code)}
                          disabled={!compare.has(r.code) && compare.codes.length >= MAX_COMPARE}
                          title={compare.has(r.code) ? "移出比較" : `加入比較（最多 ${MAX_COMPARE} 家）`}>
                          <Columns3 className={cn("h-3.5 w-3.5", compare.has(r.code) && "text-accent")} />
                        </Button>
                      </div>
                    </Td>
                  </tr>
                  {buying === r.code && runId !== undefined && (
                    <tr className="bg-well/50">
                      <td colSpan={COLS.length + 8} className="border-b border-line px-10 py-2.5">
                        <QuickBuy code={r.code} name={r.name} runId={runId} onClose={() => setBuying(null)} />
                      </td>
                    </tr>
                  )}
                  {isOpen && (
                    <tr className="bg-well/50">
                      <td colSpan={COLS.length + 8} className="border-b border-line px-10 py-2.5">
                        <div className="grid gap-1.5 md:grid-cols-2">
                          {r.conditions.map((c) => {
                            const v = c.left_value ?? c.left?.value ?? null;
                            const unit = c.unit ?? c.left?.unit ?? null;
                            const reason = c.reason ?? c.left?.reason;
                            return (
                              <div key={c.id} className="flex items-center gap-2 text-xs">
                                <StatusBadge status={c.status} compact />
                                <Badge tone="outline">{c.type === "hard" ? "硬" : "軟"}</Badge>
                                <span className="flex-1 truncate text-ink-2" title={c.label}>{c.label}</span>
                                <span className="tabular text-ink">{c.status === "missing" ? <span className="text-warn-ink" title={reason ?? ""}>資料不足</span> : fmt(v, unit)}</span>
                              </div>
                            );
                          })}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
