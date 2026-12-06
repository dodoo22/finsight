"use client";

import { Download, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, RiskBadge, Td, Th } from "@/components/ui";
import { del, put } from "@/lib/api";
import { fmt, fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useCompare, useMeta } from "@/lib/providers";
import type { Classification } from "@/lib/types";

// ------------------------------------------------------------------ 收藏清單
export function WatchlistView() {
  const { data, error, reload } = useApi<{ items: { code: string; name: string; industry: string; added_at: string; key_metrics: Record<string, number | null>; risk_flags: { level: string; message: string; code: string }[] }[] }>("/api/watchlist");
  const compare = useCompare();
  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <PageHeader title="收藏清單" description="追蹤您關注的企業。" />
      {error && <ErrorBox>{error}</ErrorBox>}
      {!data ? <Loading /> : data.items.length === 0 ? <Empty>尚未收藏企業。可在結果表、企業探索或公司頁點選收藏。</Empty> : (
        <div className="rounded-lg border border-line bg-surface">
          <table className="w-full border-collapse text-[13px]">
            <thead><tr><Th>公司</Th><Th className="text-right">ROE</Th><Th className="text-right">營收成長</Th><Th className="text-right">負債比</Th><Th className="text-right">本益比</Th><Th>風險</Th><Th>收藏時間</Th><Th className="text-right">操作</Th></tr></thead>
            <tbody>
              {data.items.map((w) => (
                <tr key={w.code}>
                  <Td><Link className="font-medium hover:text-accent" href={`/companies/${w.code}`}><span className="tabular text-ink-3">{w.code}</span> {w.name}</Link><div className="text-[11px] text-ink-3">{w.industry}</div></Td>
                  <Td className="tabular text-right">{fmt(w.key_metrics.roe, "percent")}</Td>
                  <Td className="tabular text-right">{fmt(w.key_metrics.revenue_growth, "percent")}</Td>
                  <Td className="tabular text-right">{fmt(w.key_metrics.debt_ratio, "percent")}</Td>
                  <Td className="tabular text-right">{fmt(w.key_metrics.pe, "times")}</Td>
                  <Td><div className="flex flex-wrap gap-1">{w.risk_flags.slice(0, 2).map((f) => <RiskBadge key={f.code} level={f.level}>{f.message}</RiskBadge>)}</div></Td>
                  <Td className="tabular text-xs text-ink-3">{fmtDate(w.added_at)}</Td>
                  <Td className="text-right">
                    <div className="flex justify-end gap-1">
                      <Button size="sm" onClick={() => compare.toggle(w.code)}>{compare.has(w.code) ? "移出比較" : "加入比較"}</Button>
                      <Button size="sm" variant="ghost" onClick={async () => { await del(`/api/watchlist/${w.code}`); reload(); }}><Trash2 className="h-3.5 w-3.5" /></Button>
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

// ------------------------------------------------------------------ 分析紀錄
export function HistoryView() {
  const { data, error, reload } = useApi<{ runs: { id: number; strategy_id: number | null; strategy_name: string; strategy_version: number; run_at: string; dataset_label: string;
    summary: { counts: Record<Classification, number>; universe_size: number }; top: { code: string; name: string; score: number | null }[] }[] }>("/api/runs");
  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <PageHeader title="分析紀錄" description="每次執行都會保存當時的策略版本、條件與結果，方便回溯比較。" />
      {error && <ErrorBox>{error}</ErrorBox>}
      {!data ? <Loading /> : data.runs.length === 0 ? <Empty>尚無分析紀錄</Empty> : (
        <div className="rounded-lg border border-line bg-surface">
          <table className="w-full border-collapse text-[13px]">
            <thead><tr><Th>執行時間</Th><Th>策略</Th><Th>資料</Th><Th className="text-right">完全</Th><Th className="text-right">部分</Th><Th className="text-right">資料不足</Th><Th className="text-right">不符合</Th><Th>評分前段</Th><Th /></tr></thead>
            <tbody>
              {data.runs.map((r) => (
                <tr key={r.id}>
                  <Td className="tabular text-xs">{fmtDate(r.run_at)}</Td>
                  <Td>{r.strategy_name} <Badge tone="outline">v{r.strategy_version}</Badge></Td>
                  <Td className="text-xs text-ink-3">{r.dataset_label}</Td>
                  {(["full", "partial", "insufficient", "fail"] as const).map((k) => <Td key={k} className="tabular text-right">{r.summary.counts[k]}</Td>)}
                  <Td className="text-xs text-ink-2">{r.top.slice(0, 3).map((t) => t.name).join("、") || "—"}</Td>
                  <Td className="text-right">
                    <div className="flex justify-end gap-1">
                      <Link href={`/analysis?run=${r.id}`}><Button size="sm">開啟</Button></Link>
                      <Button size="sm" variant="ghost" onClick={async () => { if (confirm("刪除此分析紀錄？")) { await del(`/api/runs/${r.id}`); reload(); } }}><Trash2 className="h-3.5 w-3.5" /></Button>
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

// ------------------------------------------------------------------ 系統設定
interface DatasetInfo {
  is_simulated: boolean; company_count: number; latest_annual: string; latest_quarter: string;
  ai: { enabled: boolean; model: string | null; mode: string };
  sync_logs: { source: string; status: string; message: string; finished_at: string }[];
  sources: { key: string; name: string; status: string; coverage: string; history: string; license: string; limits: string }[];
}

export function SettingsView() {
  const { metrics } = useMeta();
  const ds = useApi<DatasetInfo>("/api/meta/dataset");
  const research = useApi<{ consent: boolean; stats: { total: number; by_type: Record<string, number>; participants: number } }>("/api/settings/research");
  const [busy, setBusy] = useState(false);
  const STATUS: Record<string, { label: string; tone: "good" | "accent" | "neutral" | "warn" }> = {
    active: { label: "使用中", tone: "good" }, verified: { label: "已實測端點", tone: "accent" },
    documented: { label: "依官方文件", tone: "neutral" }, not_integrated: { label: "未串接", tone: "warn" },
  };

  return (
    <div className="mx-auto max-w-[1200px] space-y-4 p-6">
      <PageHeader title="系統設定" />
      <Card title="AI 設定" subtitle="API Key 只存在後端 .env，不會傳到瀏覽器。">
        {ds.data ? (
          <div className="text-[13px]">
            {ds.data.ai.enabled ? <p>已啟用 Claude（模型：<span className="font-mono">{ds.data.ai.model}</span>）。AI 只負責理解需求與撰寫摘要，所有財務數值與評分由程式計算。</p>
              : <p>目前為<b>示範模式</b>：未設定 <span className="font-mono">ANTHROPIC_API_KEY</span>。自然語言解析使用關鍵字規則（非 AI），摘要使用規則式模板。在專案根目錄的 <span className="font-mono">.env</span> 設定金鑰後重啟後端即可啟用。</p>}
          </div>
        ) : <Loading />}
      </Card>

      <Card title="研究紀錄（使用者實驗）" subtitle="預設關閉。開啟後只記錄操作事件（原始需求、AI 產生的規則、修改內容、時間），不含個人資料；匯出時參與者 ID 會再經雜湊處理。">
        {!research.data ? <Loading /> : (
          <div className="space-y-3 text-[13px]">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={research.data.consent} disabled={busy}
                onChange={async (e) => { setBusy(true); await put("/api/settings/research", { consent: e.target.checked }); research.reload(); setBusy(false); }} />
              我同意記錄本裝置的操作事件，用於研究與演算法評估
            </label>
            <div className="text-xs text-ink-3">已記錄 {research.data.stats.total} 筆事件、{research.data.stats.participants} 個匿名工作階段
              {Object.keys(research.data.stats.by_type).length > 0 && `（${Object.entries(research.data.stats.by_type).map(([k, v]) => `${k} ${v}`).join("、")}）`}</div>
            <div className="flex gap-2">
              <a href="/api/research/export?fmt=json"><Button size="sm"><Download className="h-3 w-3" />匯出 JSON</Button></a>
              <a href="/api/research/export?fmt=csv"><Button size="sm"><Download className="h-3 w-3" />匯出 CSV</Button></a>
              <Button size="sm" variant="danger" onClick={async () => { if (confirm("刪除所有研究紀錄？此動作無法復原。")) { await del("/api/research/events"); research.reload(); } }}>
                <Trash2 className="h-3 w-3" />刪除全部紀錄
              </Button>
            </div>
          </div>
        )}
      </Card>

      <Card title="資料來源" subtitle="各來源的範圍、歷史資料與授權條款（2026-12-07 檢查）。目前分析使用模擬資料。">
        {!ds.data ? <Loading /> : (
          <div className="space-y-3">
            {ds.data.sources.map((s) => (
              <div key={s.key} className="rounded-md border border-line p-3 text-[13px]">
                <div className="mb-1 flex items-center gap-2 font-medium">{s.name}<Badge tone={STATUS[s.status]?.tone ?? "neutral"}>{STATUS[s.status]?.label ?? s.status}</Badge></div>
                <dl className="grid grid-cols-[72px_1fr] gap-x-3 gap-y-0.5 text-xs text-ink-2">
                  <dt className="text-ink-3">範圍</dt><dd>{s.coverage}</dd>
                  <dt className="text-ink-3">歷史資料</dt><dd>{s.history}</dd>
                  <dt className="text-ink-3">授權</dt><dd>{s.license}</dd>
                  <dt className="text-ink-3">限制</dt><dd>{s.limits}</dd>
                </dl>
              </div>
            ))}
            <div className="text-xs text-ink-3">最近資料更新：{ds.data.sync_logs.map((l) => `${fmtDate(l.finished_at)} ${l.message}`).join("；")}</div>
          </div>
        )}
      </Card>

      <Card title="指標定義" subtitle="所有指標的計算公式、適用期間與缺失值處理方式">
        <div className="max-h-[520px] overflow-auto">
          <table className="w-full border-collapse text-[13px]">
            <thead><tr><Th>代碼</Th><Th>名稱</Th><Th>分類</Th><Th>公式</Th><Th>期間</Th><Th>缺失值處理</Th></tr></thead>
            <tbody>
              {metrics.map((m) => (
                <tr key={m.key}>
                  <Td className="font-mono text-xs">{m.key}</Td><Td>{m.name}</Td><Td className="text-xs text-ink-3">{m.category}</Td>
                  <Td className="text-xs text-ink-2">{m.formula}</Td>
                  <Td className="text-xs">{m.frequencies.map((f) => (f === "annual" ? "年" : "季")).join("／")}</Td>
                  <Td className="text-xs text-ink-3">{m.missing_rule}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
