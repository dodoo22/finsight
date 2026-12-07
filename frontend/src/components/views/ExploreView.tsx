"use client";

import { Bookmark, BookmarkCheck, Columns3 } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Button, cn, ErrorBox, Input, Loading, PageHeader, RiskBadge, Select, SimNotice, Td, Th } from "@/components/ui";
import { del, post } from "@/lib/api";
import { fmt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { MAX_COMPARE, useCompare, useMeta } from "@/lib/providers";

interface Co {
  code: string; name: string; industry: string; market: string; is_simulated: boolean; watchlisted: boolean;
  key_metrics: Record<string, number | null>; risk_count: number; high_risk_count: number;
}

const COLS = [
  { key: "roe", label: "ROE", unit: "percent" }, { key: "revenue_growth", label: "營收成長", unit: "percent" },
  { key: "gross_margin", label: "毛利率", unit: "percent" }, { key: "debt_ratio", label: "負債比", unit: "percent" },
  { key: "operating_cash_flow", label: "營業現金流", unit: "twd_k" }, { key: "free_cash_flow", label: "自由現金流", unit: "twd_k" },
  { key: "pe", label: "本益比", unit: "times" }, { key: "dividend_yield", label: "殖利率", unit: "percent" },
];

export function ExploreView() {
  const { dataset } = useMeta();
  const [q, setQ] = useState("");
  const [industry, setIndustry] = useState("");
  const [market, setMarket] = useState("");
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 }>({ key: "code", dir: 1 });
  const { data, error, reload } = useApi<{ companies: Co[] }>(`/api/companies?industry=${encodeURIComponent(industry)}&market=${encodeURIComponent(market)}`);
  const compare = useCompare();

  const rows = useMemo(() => {
    const list = (data?.companies ?? []).filter((c) => !q || c.code.toLowerCase().includes(q.toLowerCase()) || c.name.includes(q));
    return [...list].sort((a, b) => {
      if (sort.key === "code") return a.code.localeCompare(b.code) * sort.dir;
      const va = sort.key === "risk" ? a.risk_count : a.key_metrics[sort.key];
      const vb = sort.key === "risk" ? b.risk_count : b.key_metrics[sort.key];
      if (va === null) return 1;
      if (vb === null) return -1;
      return (va - vb) * sort.dir;
    });
  }, [data, q, sort]);
  const ts = (key: string) => setSort((s) => (s.key === key ? { key, dir: (s.dir * -1) as 1 | -1 } : { key, dir: -1 }));
  const sd = (key: string) => (sort.key === key ? (sort.dir === 1 ? "asc" : "desc") : null);

  return (
    <div className="mx-auto max-w-[1500px] p-6">
      <PageHeader title="企業探索" description={<span className="flex items-center gap-2">瀏覽資料庫中的企業與最新年度（FY{dataset?.latest_annual}）關鍵指標 {dataset?.is_simulated && <SimNotice />}</span>} />
      <div className="mb-3 flex flex-wrap gap-2">
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜尋代號或名稱" className="w-52" />
        <Select value={industry} onChange={(e) => setIndustry(e.target.value)} className="w-40">
          <option value="">全部產業</option>
          {dataset?.industries.map((i) => <option key={i} value={i}>{i}</option>)}
        </Select>
        <Select value={market} onChange={(e) => setMarket(e.target.value)} className="w-28">
          <option value="">上市＋上櫃</option><option value="上市">上市</option><option value="上櫃">上櫃</option>
        </Select>
        <span className="ml-auto self-center text-xs text-ink-3">{rows.length} 家</span>
      </div>
      {error && <ErrorBox>{error}</ErrorBox>}
      {!data ? <Loading /> : (
        <div className="max-h-[calc(100vh-190px)] overflow-auto rounded-2xl border border-line bg-glass-2">
          <table className="w-full border-collapse text-[13px]">
            <thead><tr>
              <Th onClick={() => ts("code")} sorted={sd("code")}>公司</Th><Th>產業</Th>
              {COLS.map((c) => <Th key={c.key} className="text-right" onClick={() => ts(c.key)} sorted={sd(c.key)}>{c.label}</Th>)}
              <Th onClick={() => ts("risk")} sorted={sd("risk")}>風險</Th><Th className="text-right">操作</Th>
            </tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.code} className="hover:bg-well/70">
                  <Td><Link href={`/companies/${c.code}`} className="font-medium hover:text-accent"><span className="tabular text-ink-3">{c.code}</span> {c.name}</Link></Td>
                  <Td className="text-ink-2">{c.industry}<span className="text-ink-3">・{c.market}</span></Td>
                  {COLS.map((col) => <Td key={col.key} className="tabular text-right">{fmt(c.key_metrics[col.key], col.unit)}</Td>)}
                  <Td>{c.risk_count > 0 ? <RiskBadge level={c.high_risk_count > 0 ? "high" : "medium"}>{c.risk_count}</RiskBadge> : <span className="text-ink-3">—</span>}</Td>
                  <Td className="text-right">
                    <div className="flex justify-end gap-1">
                      <Button size="sm" variant="ghost" title="收藏" onClick={async () => { if (c.watchlisted) await del(`/api/watchlist/${c.code}`); else await post("/api/watchlist", { code: c.code }); reload(); }}>
                        {c.watchlisted ? <BookmarkCheck className="h-3.5 w-3.5 text-accent" /> : <Bookmark className="h-3.5 w-3.5" />}
                      </Button>
                      <Button size="sm" variant="ghost" title="加入比較" onClick={() => compare.toggle(c.code)} disabled={!compare.has(c.code) && compare.codes.length >= MAX_COMPARE}>
                        <Columns3 className={cn("h-3.5 w-3.5", compare.has(c.code) && "text-accent")} />
                      </Button>
                    </div>
                  </Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
