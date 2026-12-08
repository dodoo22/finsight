"use client";

import { ArrowRight, Plus, Sparkles } from "lucide-react";
import Link from "next/link";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, SimNotice, Stat, StatusBadge } from "@/components/ui";
import { fmt, fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Classification, DatasetSummary } from "@/lib/types";

interface Dash {
  dataset: DatasetSummary;
  strategies: { id: number; name: string; description: string; version: number; updated_at: string;
                last_run: { id: number; run_at: string; counts: Record<Classification, number> } | null }[];
  recent_runs: { id: number; strategy_name: string; strategy_version: number; run_at: string; counts: Record<Classification, number> }[];
  latest_run: { id: number; strategy_name: string; run_at: string; counts: Record<Classification, number>;
                top: { code: string; name: string; industry: string; score: number | null; classification: string; match_ratio: number | null }[] } | null;
  watchlist: { code: string; name: string; industry: string; key_metrics: Record<string, number | null> }[];
}

export function DashboardView() {
  const { data, error, loading } = useApi<Dash>("/api/dashboard");
  if (error) return <div className="p-6"><ErrorBox>無法載入：{error}。請確認後端已啟動（http://127.0.0.1:8000）。</ErrorBox></div>;
  if (loading || !data) return <div className="p-6"><Loading /></div>;
  const ds = data.dataset;
  const lr = data.latest_run;

  return (
    <div className="mx-auto max-w-[1400px] p-6">
      <PageHeader title="總覽" description={<span className="flex items-center gap-2">以您的準則篩選與解釋企業財報 {ds.is_simulated && <SimNotice />}</span>}
        actions={<>
          <Link href="/builder"><Button variant="primary"><Sparkles className="h-3.5 w-3.5" />建立分析策略</Button></Link>
        </>} />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat tone="sky" i={0} label="已建立策略" value={data.strategies.length} sub={<Link href="/strategies" className="underline decoration-current/30 underline-offset-[3px] hover:decoration-current">管理策略 →</Link>} />
        <Stat tone="mint" i={1} label="最新分析：完全符合" value={lr ? lr.counts.full : "—"} sub={lr ? `${lr.strategy_name}・部分符合 ${lr.counts.partial}` : "尚未執行分析"} />
        <Stat tone="lemon" i={2} label="收藏企業" value={data.watchlist.length} sub={<Link href="/watchlist" className="underline decoration-current/30 underline-offset-[3px] hover:decoration-current">查看收藏 →</Link>} />
        <Stat tone="coral" i={3} label="財務資料" value={`FY${ds.latest_annual}`}
          sub={`${ds.company_count.toLocaleString()} 家・季資料至 ${ds.latest_quarter}${ds.latest_announce_date ? `・最近公告 ${ds.latest_announce_date}` : ""}`} />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title={lr ? `最新分析結果：${lr.strategy_name}` : "最新分析結果"}
          subtitle={lr ? `執行於 ${fmtDate(lr.run_at)}` : undefined}
          actions={lr && <Link href={`/analysis?run=${lr.id}`}><Button size="sm">完整結果<ArrowRight className="h-3 w-3" /></Button></Link>}>
          {!lr ? <Empty>尚未執行任何分析。到「我的分析策略」選擇一套策略並執行。</Empty> : (
            <>
              <div className="mb-3 flex flex-wrap gap-2 text-xs">
                {(["full", "partial", "insufficient", "fail"] as const).map((k) => (
                  <span key={k} className="flex items-center gap-1"><StatusBadge status={k} /><span className="tabular font-medium">{lr.counts[k]}</span></span>
                ))}
              </div>
              {lr.top.length === 0 ? <Empty>沒有企業通過硬性條件。可在策略編輯器查看條件影響分析與調整建議。</Empty> : (
                <div className="-mx-1 overflow-x-auto px-1"><table className="w-full whitespace-nowrap text-[14px]">
                  <thead><tr className="text-left text-[12px] text-ink-3"><th className="py-2 pr-3 font-medium">公司</th><th className="hidden pr-3 font-medium sm:table-cell">產業</th><th className="font-medium">判定</th><th className="pl-3 text-right font-medium">評分</th><th className="pl-3 text-right font-medium">條件符合率</th></tr></thead>
                  <tbody>
                    {lr.top.map((t) => (
                      <tr key={t.code} className="border-t border-line">
                        <td className="py-2 pr-3"><Link className="hover:text-accent" href={`/companies/${t.code}`}><span className="tabular text-ink-3">{t.code}</span> {t.name}</Link></td>
                        <td className="hidden pr-3 text-ink-2 sm:table-cell">{t.industry}</td>
                        <td><StatusBadge status={t.classification} /></td>
                        <td className="tabular pl-3 text-right font-medium">{t.score?.toFixed(1) ?? "—"}</td>
                        <td className="tabular pl-3 text-right">{t.match_ratio === null ? "—" : `${(t.match_ratio * 100).toFixed(0)}%`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </>
          )}
        </Card>

        <Card title="快速建立分析策略">
          <p className="mb-3 text-[14px] text-ink-2">用一句話描述您的準則，系統會轉換成可編輯的條件，經您確認後執行。</p>
          <div className="space-y-1.5">
            <Link href="/builder" className="flex items-center gap-2 rounded-xl border border-line px-3 py-2 text-[14px] hover:bg-well"><Sparkles className="h-4 w-4 text-accent" />以自然語言描述</Link>
            <Link href="/builder" className="flex items-center gap-2 rounded-xl border border-line px-3 py-2 text-[14px] hover:bg-well"><Plus className="h-4 w-4 text-ink-3" />從空白條件開始</Link>
            <Link href="/strategies" className="flex items-center gap-2 rounded-xl border border-line px-3 py-2 text-[14px] hover:bg-well"><ArrowRight className="h-4 w-4 text-ink-3" />複製範例策略修改</Link>
          </div>
        </Card>

        <Card className="lg:col-span-2" title="已建立的分析策略" actions={<Link href="/strategies"><Button size="sm" variant="ghost">全部</Button></Link>}>
          <ul className="divide-y divide-line">
            {data.strategies.slice(0, 6).map((s) => (
              <li key={s.id} className="flex items-center gap-3 py-2">
                <div className="min-w-0 flex-1">
                  <Link href={`/strategies/${s.id}`} className="text-[14px] font-medium hover:text-accent">{s.name}</Link>
                  <p className="truncate text-xs text-ink-3">{s.description}</p>
                </div>
                <Badge tone="outline">v{s.version}</Badge>
                <span className="tabular w-36 text-right text-xs text-ink-3">
                  {s.last_run ? `符合 ${s.last_run.counts.full}／部分 ${s.last_run.counts.partial}` : "尚未執行"}
                </span>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="收藏企業" actions={<Link href="/watchlist"><Button size="sm" variant="ghost">全部</Button></Link>}>
          {data.watchlist.length === 0 ? <Empty>尚未收藏企業</Empty> : (
            <ul className="divide-y divide-line">
              {data.watchlist.map((w) => (
                <li key={w.code} className="flex items-center justify-between py-1.5 text-[14px]">
                  <Link href={`/companies/${w.code}`} className="hover:text-accent"><span className="tabular text-ink-3">{w.code}</span> {w.name}</Link>
                  <span className="tabular text-xs text-ink-2">ROE {fmt(w.key_metrics.roe, "percent")}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="lg:col-span-3" title="最近分析紀錄" actions={<Link href="/history"><Button size="sm" variant="ghost">全部</Button></Link>}>
          {data.recent_runs.length === 0 ? <Empty>尚無分析紀錄</Empty> : (
            <table className="w-full text-[14px]">
              <tbody>
                {data.recent_runs.map((r) => (
                  <tr key={r.id} className="border-t border-line first:border-t-0">
                    <td className="py-1.5"><Link href={`/analysis?run=${r.id}`} className="hover:text-accent">{r.strategy_name}</Link> <span className="text-xs text-ink-3">v{r.strategy_version}</span></td>
                    <td className="tabular text-xs text-ink-3">{fmtDate(r.run_at)}</td>
                    <td className="tabular text-right text-xs">完全 {r.counts.full}・部分 {r.counts.partial}・資料不足 {r.counts.insufficient}・不符合 {r.counts.fail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>
    </div>
  );
}
