"use client";

import { Bookmark, BookmarkCheck, ShoppingCart, ChevronDown, ChevronRight, Columns3, Sparkles } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { use, useEffect, useState } from "react";
import { QuickBuy } from "@/components/paper/QuickBuy";
import { BarTrend, GroupedBars, PercentileRadar, TrendChart } from "@/components/charts";
import { Badge, Button, Card, cn, Empty, ErrorBox, Loading, RiskBadge, RiseTitle, Select, SimNotice, StatusBadge, Tabs, Td, Th } from "@/components/ui";
import { del, post } from "@/lib/api";
import { fmt, sourceLabel } from "@/lib/format";
import { useApi, useAsync } from "@/lib/hooks";
import { logEvent, MAX_COMPARE, useCompare, useMeta } from "@/lib/providers";
import type { CompanyResult, Explanation, RiskFlag, SeriesPoint, StrategySummary } from "@/lib/types";

interface Position {
  metric: string; name: string; unit: string; higher_is_better: boolean | null; value: number | null; missing_reason: string | null;
  industry_median: number | null; industry_mean: number | null; market_median: number | null; industry_rank_pct: number | null; peer_count: number;
}
interface Detail {
  company: { code: string; name: string; industry: string; market: string; description: string; is_simulated: boolean; data_source: string };
  watchlisted: boolean;
  annual: { periods: string[]; metrics: Record<string, SeriesPoint[]> };
  quarterly: { periods: string[]; metrics: Record<string, SeriesPoint[]> };
  reports: { period: string; period_end: string; announce_date: string; data_source: string; is_simulated: boolean }[];
  risk_flags: RiskFlag[]; key_metrics: Record<string, number | null>; industry_position: Position[]; radar: Position[];
  peers: Record<string, string | number | null>[]; latest_annual: string;
}

export function CompanyView({ params }: { params: Promise<{ code: string }> }) {
  const { code } = use(params);
  const sp = useSearchParams();
  const router = useRouter();
  const strategyId = sp.get("strategy");
  const { data, error, reload } = useApi<Detail>(`/api/companies/${code}`);
  const strategies = useApi<{ strategies: StrategySummary[] }>("/api/strategies");
  const [freq, setFreq] = useState<"annual" | "quarterly">("annual");
  const [buying, setBuying] = useState(false);
  const compare = useCompare();

  useEffect(() => { logEvent("company_viewed", { code, strategy_id: strategyId }); }, [code, strategyId]);

  if (error) return <div className="p-6"><ErrorBox>{error}</ErrorBox></div>;
  if (!data) return <div className="p-6"><Loading /></div>;
  const c = data.company;
  const s = freq === "annual" ? data.annual : data.quarterly;
  const m = (k: string) => s.metrics[k] ?? [];
  const src = `${sourceLabel(c.data_source)}・${freq === "annual" ? `年度 ${data.annual.periods[0]}–${data.annual.periods.at(-1)}` : `季度 ${data.quarterly.periods[0]}–${data.quarterly.periods.at(-1)}（單季，比率年化／YoY）`}`;

  return (
    <div className="mx-auto max-w-[1400px] p-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex items-center gap-3">
            <span className="tabular rounded-md bg-pill px-2.5 py-0.5 text-[14px] font-medium text-on-pill">{c.code}</span>
            <RiseTitle text={c.name} />
            {c.is_simulated && <SimNotice />}
          </div>
          <p className="mt-1 text-[14px] text-ink-2">{c.industry}・{c.market}・{c.description}</p>
        </div>
        <div className="flex items-center gap-2">
          <Select value={strategyId ?? ""} className="w-52" onChange={(e) => router.replace(e.target.value ? `/companies/${code}?strategy=${e.target.value}` : `/companies/${code}`)}>
            <option value="">選擇策略以評估符合度…</option>
            {strategies.data?.strategies.map((st) => <option key={st.id} value={st.id}>{st.name}</option>)}
          </Select>
          <Button onClick={async () => { if (data.watchlisted) await del(`/api/watchlist/${code}`); else await post("/api/watchlist", { code }); reload(); }}>
            {data.watchlisted ? <BookmarkCheck className="h-3.5 w-3.5 text-accent" /> : <Bookmark className="h-3.5 w-3.5" />}{data.watchlisted ? "已收藏" : "收藏"}
          </Button>
          <Button variant={buying ? "primary" : "secondary"} onClick={() => setBuying((b) => !b)}><ShoppingCart className="h-3.5 w-3.5" />模擬買入</Button>
          <Button onClick={() => compare.toggle(code)} disabled={!compare.has(code) && compare.codes.length >= MAX_COMPARE}>
            <Columns3 className="h-3.5 w-3.5" />{compare.has(code) ? "已加入比較" : "加入比較"}
          </Button>
        </div>
      </div>

      {buying && (
        <div className="pane mb-4 px-5 py-3.5">
          <QuickBuy code={code} name={c.name} onClose={() => setBuying(false)} />
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[3fr_2fr]">
        {strategyId ? <StrategyFit code={code} strategyId={Number(strategyId)} /> : (
          <Card title="個人化財務評分"><Empty>選擇一套策略，即可看到此公司對該策略的符合程度、評分與逐項原因。</Empty></Card>
        )}
        <Card title="同產業相對位置" subtitle={`FY${data.latest_annual}・同業百分位（越外圈越佳；負債比率已反向）`}>
          <PercentileRadar axes={data.radar.map((r) => ({ key: r.metric, label: r.name.replace(/（.*）/, "").replace(/ .*$/, "") }))}
            series={[{ key: "self", label: c.name, values: Object.fromEntries(data.radar.map((r) => [r.metric, r.industry_rank_pct])) }]} />
          <div className="grid grid-cols-3 gap-2 text-xs">
            {data.radar.map((r) => (
              <div key={r.metric}>
                <div className="truncate text-ink-3">{r.name}</div>
                <div className="tabular font-medium">{fmt(r.value, r.unit)}</div>
                <div className="tabular text-[12px] text-ink-3">同業中位 {fmt(r.industry_median, r.unit)}</div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[3fr_2fr]">
        <Card title="財務風險提醒" subtitle={`依 FY${data.latest_annual} 年度資料自動檢查（與策略無關）`}>
          {data.risk_flags.length === 0 ? <p className="text-[14px] text-ink-3">未偵測到預設的風險訊號。</p> : (
            <ul className="space-y-1.5">
              {data.risk_flags.map((f) => (
                <li key={f.code} className="flex items-center gap-2 text-[14px]">
                  <RiskBadge level={f.level}>{f.level === "high" ? "高" : f.level === "medium" ? "中" : "提示"}</RiskBadge>
                  <span>{f.message}</span><span className="text-xs text-ink-3">（{f.period}）</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <SummaryCard code={code} />
      </div>

      <div className="mb-3 mt-6 flex items-center justify-between">
        <h2 className="text-[15px] font-semibold">財務趨勢</h2>
        <Tabs value={freq} onChange={setFreq} items={[{ value: "annual", label: "年度" }, { value: "quarterly", label: "季度" }]} />
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card title="營業收入" subtitle={src}><BarTrend data={m("revenue")} unit="twd_k" label="營業收入" /></Card>
        <Card title="稅後淨利" subtitle={src}><BarTrend data={m("net_income")} unit="twd_k" label="稅後淨利" colorIndex={2} /></Card>
        <Card title="獲利率" subtitle={src}>
          <TrendChart unit="percent" series={[
            { key: "gm", label: "毛利率", data: m("gross_margin") },
            { key: "om", label: "營業利益率", data: m("operating_margin") },
            { key: "nm", label: "淨利率", data: m("net_margin") }]} />
        </Card>
        <Card title="報酬率" subtitle={src}>
          <TrendChart unit="percent" series={[
            { key: "roe", label: "ROE", data: m("roe") }, { key: "roa", label: "ROA", data: m("roa") }, { key: "roic", label: "ROIC", data: m("roic") }]} />
        </Card>
        <Card title="財務結構" subtitle={src}>
          <GroupedBars unit="twd_k" series={[
            { key: "ta", label: "總資產", data: m("total_assets") }, { key: "tl", label: "總負債", data: m("total_liabilities") },
            { key: "eq", label: "股東權益", data: m("equity") }]} />
        </Card>
        <Card title="負債比率" subtitle={src}><TrendChart unit="percent" series={[{ key: "dr", label: "負債比率", data: m("debt_ratio") }]} /></Card>
        <Card title="現金流量" subtitle={src}>
          <GroupedBars unit="twd_k" series={[
            { key: "ocf", label: "營業現金流", data: m("operating_cash_flow") }, { key: "icf", label: "投資現金流", data: m("investing_cash_flow") },
            { key: "fcf", label: "自由現金流", data: m("free_cash_flow") }]} />
        </Card>
        <Card title="營業現金流 ÷ 淨利" subtitle={`${src}・> 1 代表獲利有現金支撐`}>
          <TrendChart unit="times" series={[{ key: "q", label: "OCF/NI", data: m("ocf_to_net_income") }]} />
        </Card>
        <Card title="估值：本益比" subtitle={`${src}・EPS ≤ 0 時不計算`}><TrendChart unit="times" series={[{ key: "pe", label: "本益比", data: m("pe") }]} /></Card>
        <Card title="估值：股價淨值比與殖利率" subtitle={src}>
          {freq === "annual"
            ? <TrendChart unit="percent" series={[{ key: "dy", label: "現金殖利率", data: m("dividend_yield") }]} />
            : <TrendChart unit="times" series={[{ key: "pb", label: "股價淨值比", data: m("pb") }]} />}
        </Card>
      </div>

      <Card className="mt-4" title="同產業比較" subtitle={`FY${data.latest_annual}・${c.industry}・同業 PR：百分位排名（已依指標方向調整，越高越佳）`}>
        <div className="max-h-[480px] overflow-auto">
          <table className="w-full border-collapse text-[14px]">
            <thead><tr><Th>指標</Th><Th className="text-right">本公司</Th><Th className="text-right">同業中位數</Th><Th className="text-right">同業平均</Th><Th className="text-right">全市場中位數</Th><Th className="text-right">同業 PR</Th><Th>計算方式</Th></tr></thead>
            <tbody>
              {data.industry_position.map((p) => (
                <tr key={p.metric}>
                  <Td>{p.name}</Td>
                  <Td className="tabular text-right font-medium">{p.value === null ? <span className="text-warn-ink" title={p.missing_reason ?? ""}>資料不足</span> : fmt(p.value, p.unit)}</Td>
                  <Td className="tabular text-right">{fmt(p.industry_median, p.unit)}</Td>
                  <Td className="tabular text-right">{fmt(p.industry_mean, p.unit)}</Td>
                  <Td className="tabular text-right">{fmt(p.market_median, p.unit)}</Td>
                  <Td className="tabular text-right">{p.industry_rank_pct === null ? "—" : Math.round(p.industry_rank_pct)}</Td>
                  <Td className="max-w-[360px] truncate text-xs text-ink-3"><FormulaOf k={p.metric} /></Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="mt-4" title="資料來源與財報期間">
        <table className="w-full text-[14px]">
          <thead><tr><Th>期間</Th><Th>期末日</Th><Th>公告日</Th><Th>來源</Th></tr></thead>
          <tbody>
            {data.reports.map((r) => (
              <tr key={r.period}><Td>FY{r.period}</Td><Td className="tabular">{r.period_end}</Td><Td className="tabular">{r.announce_date ?? "—"}</Td>
                <Td>{r.is_simulated ? <Badge tone="warn">模擬資料</Badge> : sourceLabel(r.data_source)}</Td></tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function FormulaOf({ k }: { k: string }) {
  const { byKey } = useMeta();
  return <span title={byKey[k]?.formula}>{byKey[k]?.formula ?? ""}</span>;
}

function StrategyFit({ code, strategyId }: { code: string; strategyId: number }) {
  const [open, setOpen] = useState<string | null>(null);
  const { data, error: err } = useAsync(`${code}|${strategyId}`, () =>
    post<{ strategy: { name: string; version: number }; in_universe: boolean; result: CompanyResult; explanation: Explanation }>(
      `/api/companies/${code}/evaluation`, { strategy_id: strategyId }));
  if (err) return <Card title="策略符合程度"><ErrorBox>{err}</ErrorBox></Card>;
  if (!data) return <Card title="策略符合程度"><Loading /></Card>;
  const r = data.result;
  const ex = data.explanation;
  return (
    <Card title={`策略符合程度：${data.strategy.name}`} subtitle={`v${data.strategy.version}${data.in_universe ? "" : "・注意：此公司不在策略適用範圍內，以下僅供參考"}`}>
      <div className="mb-3 flex flex-wrap items-center gap-5">
        <div><div className="text-xs text-ink-3">個人化評分</div><div className="tabular text-3xl font-semibold">{r.score?.toFixed(1) ?? "—"}</div></div>
        <div><div className="text-xs text-ink-3">判定</div><div className="mt-1"><StatusBadge status={r.classification} /></div></div>
        <div><div className="text-xs text-ink-3">條件</div><div className="tabular mt-1 text-[14px]">符合 {r.passed}・未達 {r.failed}・資料不足 {r.missing}</div></div>
      </div>
      <p className="mb-1 text-[14px] leading-relaxed">{ex.summary}</p>
      {ex.score_note && <p className="mb-3 text-xs text-ink-3">{ex.score_note}</p>}
      <ul className="divide-y divide-line rounded-xl border border-line">
        {ex.items.map((it) => (
          <li key={it.condition_id} className="px-3 py-2">
            <button className="flex w-full items-start gap-2 text-left" onClick={() => setOpen(open === it.condition_id ? null : it.condition_id)}>
              <StatusBadge status={it.status} compact />
              <Badge tone="outline">{it.type === "hard" ? "硬" : "軟"}</Badge>
              <span className="flex-1 text-[14px] leading-snug">{it.text}</span>
              {open === it.condition_id ? <ChevronDown className="mt-0.5 h-3.5 w-3.5 text-ink-3" /> : <ChevronRight className="mt-0.5 h-3.5 w-3.5 text-ink-3" />}
            </button>
            {open === it.condition_id && (
              <div className="mt-2 space-y-1 rounded-lg bg-well px-3 py-2 text-[12px] text-ink-2">
                <div>規則 ID：<span className="font-mono">{it.trace.rule_id}</span>　條件：{it.label}</div>
                {it.trace.formula && <div>指標公式：{it.trace.metric_name}＝{it.trace.formula}</div>}
                <div>左側：{it.trace.left.description}＝{fmt(it.trace.left.value, it.trace.left.unit)}{it.trace.left.periods.length > 0 && `（期間 ${it.trace.left.periods.join("、")}）`}</div>
                {it.trace.right && <div>比較基準：{it.trace.right.description}＝{fmt(it.trace.right.value, it.trace.right.unit)}</div>}
                {Object.keys(it.trace.left.inputs ?? {}).length > 0 && (
                  <div className="font-mono break-all">原始輸入：{JSON.stringify(it.trace.left.inputs)}</div>
                )}
                <div>資料來源：{it.trace.data_source}</div>
              </div>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-[12px] text-ink-3">{ex.disclaimer}</p>
    </Card>
  );
}

function SummaryCard({ code }: { code: string }) {
  const { dataset } = useMeta();
  const [ai, setAi] = useState(false);
  const { data, error, loading } = useApi<{ mode: string; label: string; text: string; facts: { period: string } }>(`/api/companies/${code}/summary?ai=${ai}`);
  return (
    <Card title="分析摘要" subtitle={data?.label}
      actions={dataset?.ai.enabled && !ai && <Button size="sm" onClick={() => setAi(true)}><Sparkles className="h-3 w-3" />產生 AI 摘要</Button>}>
      {loading ? <Loading label={ai ? "AI 撰寫中…" : "載入中…"} /> : error ? <ErrorBox>{error}</ErrorBox> : (
        <>
          <p className={cn("whitespace-pre-line text-[14px] leading-relaxed")}>{data?.text}</p>
          <p className="mt-2 text-[12px] text-ink-3">摘要僅根據系統計算的 FY{data?.facts.period} 指標與同業中位數撰寫，不構成投資建議。</p>
        </>
      )}
    </Card>
  );
}
