"use client";

import { Sparkles, X } from "lucide-react";
import Link from "next/link";
import { Fragment, useEffect, useState } from "react";
import { PercentileRadar, TrendChart } from "@/components/charts";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, RiskBadge, Select, SimNotice, StatusBadge, Td, Th } from "@/components/ui";
import { post } from "@/lib/api";
import { fmt } from "@/lib/format";
import { useApi, useAsync } from "@/lib/hooks";
import { logEvent, useCompare, useMeta } from "@/lib/providers";
import type { MetricDef, RiskFlag, SeriesPoint, StrategySummary } from "@/lib/types";

interface CompareResp {
  latest_annual: string; is_simulated: boolean;
  metric_defs: Record<string, MetricDef>;
  summary: { mode: string; label: string; text: string };
  strategy: { name: string } | null;
  companies: {
    code: string; name: string; industry: string; metrics: Record<string, number | null>; risk_flags: RiskFlag[];
    radar: { metric: string; name: string; industry_rank_pct: number | null }[];
    history: { periods: string[]; metrics: Record<string, SeriesPoint[]> };
    strategy?: { classification: string; score: number | null; passed: number; failed: number; missing: number; total: number;
                 conditions: { id: string; label: string; status: string; type: string }[] };
  }[];
}

const HIST = [
  { key: "revenue", label: "營業收入", unit: "twd_k" }, { key: "net_income", label: "稅後淨利", unit: "twd_k" },
  { key: "roe", label: "ROE", unit: "percent" }, { key: "gross_margin", label: "毛利率", unit: "percent" },
  { key: "debt_ratio", label: "負債比率", unit: "percent" }, { key: "free_cash_flow", label: "自由現金流", unit: "twd_k" },
];
const GROUPS: { title: string; keys: string[] }[] = [
  { title: "成長", keys: ["revenue", "revenue_growth", "net_income", "net_income_growth", "eps"] },
  { title: "獲利能力", keys: ["gross_margin", "operating_margin", "net_margin", "roe", "roa", "roic"] },
  { title: "財務結構", keys: ["debt_ratio", "equity_multiplier", "current_ratio", "quick_ratio", "interest_coverage"] },
  { title: "現金流與盈餘品質", keys: ["operating_cash_flow", "free_cash_flow", "ocf_to_net_income", "non_operating_ratio", "asset_turnover"] },
  { title: "評價", keys: ["pe", "pb", "dividend_yield"] },
];

export function CompareView() {
  const { codes, toggle, clear } = useCompare();
  const strategies = useApi<{ strategies: StrategySummary[] }>("/api/strategies");
  const [strategyId, setStrategyId] = useState("");
  const [ai, setAi] = useState(false);
  const { dataset } = useMeta();
  const req = codes.length ? JSON.stringify({ codes, strategy_id: strategyId ? Number(strategyId) : null, ai }) : null;
  const res = useAsync<CompareResp>(req, () => post<CompareResp>("/api/compare", JSON.parse(req as string)));
  const data = res.data ?? (res.loading ? res.stale ?? null : null);
  const err = res.error;
  const loading = res.loading;
  useEffect(() => { if (req) logEvent("comparison_viewed", JSON.parse(req)); }, [req]);

  const best = (key: string): string | null => {
    if (!data) return null;
    const def = data.metric_defs[key];
    const vals = data.companies.map((c) => [c.code, c.metrics[key]] as const).filter(([, v]) => v !== null) as [string, number][];
    if (vals.length < 2 || def.higher_is_better === null) return null;
    vals.sort((a, b) => (def.higher_is_better === false ? a[1] - b[1] : b[1] - a[1]));
    return vals[0][0];
  };

  return (
    <div className="mx-auto max-w-[1400px] p-6">
      <PageHeader title="企業比較" description="從結果表、企業探索或個別公司頁加入比較（最多 5 家）。"
        actions={<>
          <Select value={strategyId} onChange={(e) => setStrategyId(e.target.value)} className="w-56">
            <option value="">不套用策略</option>
            {strategies.data?.strategies.map((s) => <option key={s.id} value={s.id}>以「{s.name}」評估</option>)}
          </Select>
          {codes.length > 0 && <Button variant="ghost" onClick={clear}>清空</Button>}
        </>} />
      {codes.length === 0 ? <Empty>尚未選擇比較企業。<Link href="/explore" className="text-accent">前往企業探索 →</Link></Empty> : (
        <>
          <div className="mb-4 flex flex-wrap gap-2">
            {codes.map((c) => {
              const co = data?.companies.find((x) => x.code === c);
              return (
                <span key={c} className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-glass-2 px-2 py-1 text-[13px]">
                  <span className="tabular text-ink-3">{c}</span>{co?.name}
                  <button onClick={() => toggle(c)} className="text-ink-3 hover:text-ink"><X className="h-3 w-3" /></button>
                </span>
              );
            })}
            {data?.is_simulated && <SimNotice />}
          </div>
          {err && <ErrorBox>{err}</ErrorBox>}
          {loading && !data ? <Loading /> : data && (
            <div className="space-y-4">
              <Card title="比較摘要" subtitle={data.summary.label}
                actions={dataset?.ai.enabled && !ai && <Button size="sm" onClick={() => setAi(true)}><Sparkles className="h-3 w-3" />AI 比較摘要</Button>}>
                <p className="whitespace-pre-line text-[13px] leading-relaxed">{data.summary.text}</p>
                <p className="mt-2 text-[11px] text-ink-3">摘要依計算結果說明取捨，不提供買賣建議。</p>
              </Card>

              {data.strategy && (
                <Card title={`個人化條件符合程度：${data.strategy.name}`}>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-[13px]">
                      <thead><tr><Th>條件</Th>{data.companies.map((c) => <Th key={c.code} className="text-center">{c.name}</Th>)}</tr></thead>
                      <tbody>
                        <tr><Td className="font-medium">判定／評分</Td>{data.companies.map((c) => (
                          <Td key={c.code} className="text-center"><StatusBadge status={c.strategy!.classification} /> <span className="tabular ml-1 font-semibold">{c.strategy!.score?.toFixed(1) ?? "—"}</span></Td>))}</tr>
                        {data.companies[0].strategy!.conditions.map((cond, i) => (
                          <tr key={cond.id}>
                            <Td className="text-ink-2"><Badge tone="outline" className="mr-1">{cond.type === "hard" ? "硬" : "軟"}</Badge>{cond.label}</Td>
                            {data.companies.map((c) => <Td key={c.code} className="text-center"><StatusBadge status={c.strategy!.conditions[i].status} /></Td>)}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
              )}

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-[2fr_1fr]">
                <Card title="財務指標比較" subtitle={`FY${data.latest_annual}・▲ 標示該列較佳者（依指標方向）`}>
                  <div className="max-h-[560px] overflow-auto">
                    <table className="w-full border-collapse text-[13px]">
                      <thead><tr><Th>指標</Th>{data.companies.map((c) => <Th key={c.code} className="text-right">{c.name}</Th>)}</tr></thead>
                      <tbody>
                        {GROUPS.map((g) => (
                          <Fragment key={g.title}>
                            <tr><td colSpan={data.companies.length + 1} className="bg-well px-3 py-1 text-[11px] font-semibold text-ink-3">{g.title}</td></tr>
                            {g.keys.map((k) => {
                              const b = best(k);
                              const def = data.metric_defs[k];
                              return (
                                <tr key={k}>
                                  <Td className="text-ink-2" >{def.name}</Td>
                                  {data.companies.map((c) => (
                                    <Td key={c.code} className={`tabular text-right ${b === c.code ? "font-semibold" : ""}`}>
                                      {c.metrics[k] === null ? <span className="text-warn-ink">資料不足</span> : fmt(c.metrics[k], def.unit)}{b === c.code && " ▲"}
                                    </Td>
                                  ))}
                                </tr>
                              );
                            })}
                          </Fragment>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
                <div className="space-y-4">
                  <Card title="產業相對位置" subtitle={data.companies.length > 3 ? "同業百分位・雷達圖僅顯示前 3 家以維持可辨識度" : "同業百分位（越外圈越佳）"}>
                    <PercentileRadar axes={data.companies[0].radar.map((r) => ({ key: r.metric, label: r.name.replace(/（.*）/, "").replace(/ .*$/, "") }))}
                      series={data.companies.map((c) => ({ key: c.code, label: c.name, values: Object.fromEntries(c.radar.map((r) => [r.metric, r.industry_rank_pct])) }))} />
                  </Card>
                  <Card title="優勢與風險">
                    <ul className="space-y-3">
                      {data.companies.map((c) => {
                        const strong = c.radar.filter((r) => (r.industry_rank_pct ?? 0) >= 70).map((r) => r.name);
                        return (
                          <li key={c.code} className="text-xs">
                            <div className="mb-1 text-[13px] font-medium">{c.name}<span className="ml-1 text-ink-3">{c.industry}</span></div>
                            <div className="text-ink-2">同業前 30%：{strong.length ? strong.join("、") : "無"}</div>
                            <div className="mt-1 flex flex-wrap gap-1">
                              {c.risk_flags.length === 0 ? <span className="text-ink-3">未偵測到風險訊號</span> : c.risk_flags.map((f) => <RiskBadge key={f.code} level={f.level}>{f.message}</RiskBadge>)}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  </Card>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                {HIST.map((h) => (
                  <Card key={h.key} title={`歷史趨勢：${h.label}`} subtitle="年度資料">
                    <TrendChart unit={h.unit} zeroLine={h.unit === "twd_k"}
                      series={data.companies.map((c) => ({ key: c.code, label: c.name, data: c.history.metrics[h.key] ?? [] }))} />
                  </Card>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
