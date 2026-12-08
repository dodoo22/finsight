"use client";

import { Download, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card, cn, Empty, ErrorBox, Input, Loading, PageHeader, RiskBadge, Tabs, Td, Th } from "@/components/ui";
import { ApiError, del, post, put } from "@/lib/api";
import { fmt, fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { PALETTES, useAppearance, useCompare, useMeta } from "@/lib/providers";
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
        <div className="rounded-xl border border-line bg-glass-2">
          <table className="w-full border-collapse text-[14px]">
            <thead><tr><Th>公司</Th><Th className="text-right">ROE</Th><Th className="text-right">營收成長</Th><Th className="text-right">負債比</Th><Th className="text-right">本益比</Th><Th>風險</Th><Th>收藏時間</Th><Th className="text-right">操作</Th></tr></thead>
            <tbody>
              {data.items.map((w) => (
                <tr key={w.code}>
                  <Td><Link className="font-medium hover:text-accent" href={`/companies/${w.code}`}><span className="tabular text-ink-3">{w.code}</span> {w.name}</Link><div className="text-[12px] text-ink-3">{w.industry}</div></Td>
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
        <div className="rounded-xl border border-line bg-glass-2">
          <table className="w-full border-collapse text-[14px]">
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
  ai: { enabled: boolean; model: string | null; provider?: string | null; mode: string };
  sync_logs: { source: string; status: string; message: string; finished_at: string }[];
  sources: { key: string; name: string; status: string; coverage: string; history: string; license: string; limits: string }[];
}

export function SettingsView() {
  const { metrics } = useMeta();
  const ds = useApi<DatasetInfo>("/api/meta/dataset");
  const research = useApi<{ consent: boolean; stats: { total: number; by_type: Record<string, number>; participants: number } }>("/api/settings/research");
  const [busy, setBusy] = useState(false);
  const STATUS: Record<string, { label: string; tone: "good" | "accent" | "neutral" | "warn" }> = {
    integrated: { label: "已整合", tone: "good" }, verified: { label: "已實測端點", tone: "accent" },
    documented: { label: "依官方文件", tone: "neutral" }, not_integrated: { label: "未串接", tone: "warn" },
  };

  return (
    <div className="mx-auto max-w-[1200px] space-y-4 p-6">
      <PageHeader title="系統設定" />
      <AppearanceCard />
      <Card title="AI 設定" subtitle="API Key 只存在後端 .env，不會傳到瀏覽器。">
        {ds.data ? (
          <div className="text-[14px]">
            {ds.data.ai.enabled ? <p>已啟用 {ds.data.ai.provider ?? "AI"}（模型：<span className="font-mono">{ds.data.ai.model}</span>）。AI 只負責理解需求與撰寫摘要，所有財務數值與評分由程式計算。</p>
              : <p>目前為<b>示範模式</b>：未設定 <span className="font-mono">GEMINI_API_KEY</span> 或 <span className="font-mono">ANTHROPIC_API_KEY</span>。自然語言解析使用關鍵字規則（非 AI），摘要使用規則式模板。在專案根目錄的 <span className="font-mono">.env</span> 設定金鑰後重啟後端即可啟用。</p>}
          </div>
        ) : <Loading />}
      </Card>

      <Card title="研究紀錄（使用者實驗）" subtitle="預設關閉。開啟後只記錄操作事件（原始需求、AI 產生的規則、修改內容、時間），不含個人資料；匯出時參與者 ID 會再經雜湊處理。">
        {!research.data ? <Loading /> : (
          <div className="space-y-3 text-[14px]">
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

      <DataSourceCard />

      <Card title="資料來源說明" subtitle="各來源的範圍、歷史資料與授權條款（2026-12-07 檢查）。">
        {!ds.data ? <Loading /> : (
          <div className="space-y-3">
            {ds.data.sources.map((s) => (
              <div key={s.key} className="rounded-xl border border-line p-3 text-[14px]">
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
          <table className="w-full border-collapse text-[14px]">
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

// ------------------------------------------------------------------ 資料來源切換與 FinMind 匯入
interface SourcesInfo {
  active: string;
  sources: { key: string; label: string; company_count: number; latest_annual: number | null }[];
  finmind: {
    token_configured: boolean; default_codes: string[];
    job: { running: boolean; progress: string[]; result: { status: string; message: string } | null };
  };
}

function DataSourceCard() {
  const info = useApi<SourcesInfo>("/api/data/sources");
  const [codes, setCodes] = useState("");
  const [industries, setIndustries] = useState<string[]>([]);
  const catalog = useApi<{ industries: { industry: string; total: number; imported: number; cached: number }[]; total: number; imported: number; note: string }>("/api/data/finmind/catalog");
  const [err, setErr] = useState<string | null>(null);
  const running = !!info.data?.finmind.job.running;
  const { reload } = info;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [running, reload]);

  if (!info.data) return <Card title="分析資料來源">{info.error ? <ErrorBox>{info.error}</ErrorBox> : <Loading />}</Card>;
  const { active, sources, finmind } = info.data;
  const job = finmind.job;

  const switchTo = async (key: string) => {
    setErr(null);
    try {
      await put("/api/data/source", { source: key });
      window.location.reload(); // every page reads the dataset; reload so all of them use the new source
    } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); }
  };
  const startImport = async () => {
    setErr(null);
    try {
      await post("/api/data/finmind/import", { codes: codes.split(/[\s,，、]+/).filter(Boolean), industries });
      reload();
    } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); }
  };

  return (
    <Card title="分析資料來源" subtitle="一次只分析一種資料來源，模擬資料與真實資料不會混在同一個比較基準中。">
      <div className="space-y-4 text-[14px]">
        <div className="grid gap-2 sm:grid-cols-2">
          {sources.map((s) => (
            <div key={s.key} className={cn("flex items-center justify-between rounded-xl border px-3 py-2.5", s.key === active ? "border-accent bg-accent-soft/40" : "border-line")}>
              <div>
                <div className="font-medium">{s.label}</div>
                <div className="text-xs text-ink-3">{s.company_count} 家{s.latest_annual ? `・最新年度 FY${s.latest_annual}` : ""}</div>
              </div>
              {s.key === active ? <Badge tone="accent">使用中</Badge>
                : <Button size="sm" disabled={s.company_count === 0 || running} onClick={() => switchTo(s.key)}>切換</Button>}
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-line p-3">
          <div className="mb-1 font-medium">從 FinMind 匯入真實財報</div>
          <p className="mb-2 text-xs text-ink-3">
            {finmind.token_configured ? "已設定 FINMIND_TOKEN。" : "未設定 FINMIND_TOKEN：可匯入，但每小時請求額度較低（每家公司約 5 次請求）。"}
            代號與產業都留空則匯入預設 {finmind.default_codes.length} 家（各產業至少 3 家）。金融業財報格式不同，暫不支援。已下載的資料會快取在本機，重新匯入不會重複消耗額度。
          </p>
          <div className="flex gap-2">
            <Input value={codes} onChange={(e) => setCodes(e.target.value)} placeholder="股票代號，以空白或逗號分隔，例如 2330 2317 2454" className="flex-1" disabled={running} />
            <Button variant="primary" onClick={startImport} disabled={running}>{running ? "匯入中…" : "開始匯入"}</Button>
          </div>
          <details className="mt-3">
            <summary className="cursor-pointer text-[13px] text-ink-2">
              或依產業匯入{industries.length > 0 && `（已選 ${industries.length} 個產業，共 ${catalog.data?.industries.filter((d) => industries.includes(d.industry)).reduce((a, d) => a + d.total, 0) ?? 0} 家）`}
            </summary>
            {catalog.error && <p className="mt-2 text-xs text-warn-ink">{catalog.error}</p>}
            {catalog.data && (
              <>
                <p className="mt-2 text-xs text-ink-3">FinMind 清單共 {catalog.data.total} 家，已匯入 {catalog.data.imported} 家。{catalog.data.note}</p>
                <div className="mt-2 grid max-h-56 gap-1 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3">
                  {catalog.data.industries.map((d) => (
                    <label key={d.industry} className="flex items-center gap-2 rounded-md px-2 py-1 text-[13px] hover:bg-well">
                      <input type="checkbox" disabled={running} checked={industries.includes(d.industry)}
                        onChange={(e) => setIndustries(e.target.checked ? [...industries, d.industry] : industries.filter((x) => x !== d.industry))} />
                      <span className="flex-1">{d.industry}</span>
                      <span className="tabular text-xs text-ink-3">{d.imported}/{d.total} 已匯入・{d.cached} 已快取</span>
                    </label>
                  ))}
                </div>
              </>
            )}
          </details>
          {(running || job.progress.length > 0) && (
            <div className="mt-2 max-h-40 overflow-auto rounded-lg bg-well p-2 font-mono text-[12px] text-ink-2">
              {job.progress.map((l, i) => <div key={i}>{l}</div>)}
              {running && <div className="text-ink-3">下載中…</div>}
            </div>
          )}
          {job.result && <p className={cn("mt-2 text-xs", job.result.status === "ok" ? "text-good-ink" : "text-warn-ink")}>{job.result.message}</p>}
        </div>
        {err && <ErrorBox>{err}</ErrorBox>}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ 外觀
function AppearanceCard() {
  const { theme, setTheme, palette, setPalette } = useAppearance();
  return (
    <Card title="外觀" subtitle="主題與配色只存在這台裝置的瀏覽器。圖表資料色固定使用色盲友善配色，不隨配色改變。">
      <div className="flex flex-wrap items-center gap-6 text-[14px]">
        <div className="flex items-center gap-3">
          <span className="text-ink-2">主題</span>
          <Tabs value={theme} onChange={setTheme} items={[{ value: "light" as const, label: "淺色" }, { value: "dark" as const, label: "深色" }]} />
        </div>
        <div className="flex items-center gap-3">
          <span className="text-ink-2">配色</span>
          <div className="flex gap-2" role="radiogroup" aria-label="配色">
            {PALETTES.map((p) => (
              <button key={p.id} type="button" role="radio" aria-checked={palette === p.id} onClick={() => setPalette(p.id)}
                className={cn("flex items-center gap-2 rounded-lg py-1.5 pl-1.5 pr-3 text-xs font-medium transition-colors",
                  palette === p.id ? "bg-pill text-on-pill" : "bg-glass-2 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line)] hover:text-ink")}>
                <span className="flex -space-x-1.5">
                  {p.swatch.map((c) => <span key={c} className="h-5 w-5 rounded-full ring-2 ring-[var(--color-glass-3)]" style={{ background: c }} />)}
                </span>
                {p.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </Card>
  );
}
