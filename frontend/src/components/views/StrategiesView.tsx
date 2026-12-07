"use client";

import { Copy, History, Pencil, Play, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Badge, Button, Card, cn, Empty, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { api, del, post } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { logEvent } from "@/lib/providers";
import type { StrategySummary } from "@/lib/types";

const CATEGORY: Record<string, string> = { value: "價值", growth: "成長", quality: "穩健", cashflow: "現金流", custom: "自訂" };

export function StrategiesView() {
  const router = useRouter();
  const { data, error, loading, reload } = useApi<{ strategies: StrategySummary[] }>("/api/strategies");
  const [busy, setBusy] = useState<number | null>(null);
  const [versionsOf, setVersionsOf] = useState<number | null>(null);
  const [versions, setVersions] = useState<{ version: number; change_note: string; created_at: string; name: string }[]>([]);
  const [err, setErr] = useState<string | null>(null);

  async function run(id: number) {
    setBusy(id);
    try {
      const r = await post<{ id: number }>(`/api/strategies/${id}/run`, {});
      logEvent("strategy_run", { strategy_id: id, run_id: r.id });
      router.push(`/analysis?run=${r.id}`);
    } catch (e) { setErr((e as Error).message); setBusy(null); }
  }
  async function showVersions(id: number) {
    if (versionsOf === id) { setVersionsOf(null); return; }
    const v = await api<{ versions: typeof versions }>(`/api/strategies/${id}/versions`);
    setVersions(v.versions);
    setVersionsOf(id);
  }
  async function restore(id: number, version: number) {
    if (!confirm(`將策略還原為第 ${version} 版的內容？（會建立新版本，不會刪除歷史）`)) return;
    await post(`/api/strategies/${id}/restore/${version}`, {});
    setVersionsOf(null);
    reload();
  }

  return (
    <div className="mx-auto max-w-[1200px] p-6">
      <PageHeader title="我的分析策略" description="每套策略都會保留版本紀錄，可隨時重新執行、複製或還原。"
        actions={<Link href="/builder"><Button variant="primary"><Plus className="h-3.5 w-3.5" />新增策略</Button></Link>} />
      {err && <div className="mb-3"><ErrorBox>{err}</ErrorBox></div>}
      {error && <ErrorBox>{error}</ErrorBox>}
      {loading && !data ? <Loading /> : data && data.strategies.length === 0 ? <Empty>尚無策略</Empty> : (
        <div className="space-y-3">
          {data?.strategies.map((s) => (
            <Card key={s.id}>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
                <div className="flex min-w-0 basis-full items-center gap-2 sm:basis-0 sm:flex-1">
                  <Link href={`/strategies/${s.id}`} className="truncate text-[16px] font-semibold hover:text-accent">{s.name}</Link>
                  <Badge tone="outline">{CATEGORY[s.category] ?? s.category}</Badge>
                  <Badge tone="neutral">v{s.version}</Badge>
                </div>
                <div className="flex items-center gap-1">
                  <Button variant="primary" size="sm" loading={busy === s.id} onClick={() => run(s.id)}><Play className="h-3 w-3" />執行</Button>
                  <Link href={`/strategies/${s.id}`}><Button size="sm"><Pencil className="h-3 w-3" />編輯</Button></Link>
                  <Button size="sm" variant="ghost" className="w-8 !px-0" title="複製" aria-label={`複製「${s.name}」`}
                    onClick={async () => { await post(`/api/strategies/${s.id}/duplicate`, {}); reload(); }}><Copy className="h-3.5 w-3.5" /></Button>
                  <Button size="sm" variant="ghost" className={cn("w-8 !px-0", versionsOf === s.id && "bg-well text-ink")} title="版本紀錄" aria-label={`「${s.name}」版本紀錄`}
                    onClick={() => showVersions(s.id)}><History className="h-3.5 w-3.5" /></Button>
                  <Button size="sm" variant="ghost" className="w-8 !px-0 hover:bg-bad-soft hover:text-bad-ink" title="刪除" aria-label={`刪除「${s.name}」`} onClick={async () => {
                    if (confirm(`確定刪除「${s.name}」？此動作無法復原（分析紀錄會保留）。`)) { await del(`/api/strategies/${s.id}`); reload(); }
                  }}><Trash2 className="h-3.5 w-3.5" /></Button>
                </div>
              </div>
              <p className="mt-2 line-clamp-2 max-w-4xl text-[13.5px] leading-relaxed text-ink-3" title={s.description || undefined}>{s.description || "（無描述）"}</p>
              <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-line pt-3 text-[12.5px] text-ink-3">
                <span><span className="tabular text-ink-2">{s.condition_count}</span> 項條件</span>
                <span aria-hidden="true" className="hidden text-line-strong sm:inline">·</span>
                <span>適用產業 <span className="text-ink-2">{s.industries.length ? s.industries.join("、") : "全部"}</span></span>
                <span aria-hidden="true" className="hidden text-line-strong sm:inline">·</span>
                <span>更新於 <span className="tabular">{fmtDate(s.updated_at)}</span></span>
                {s.last_run && (
                  <span className="flex items-center gap-1.5 sm:ml-auto">上次執行
                    <Badge tone="good">完全符合 {s.last_run.counts.full}</Badge>
                    <Badge tone="neutral">部分符合 {s.last_run.counts.partial}</Badge>
                  </span>
                )}
              </div>
              {versionsOf === s.id && (
                <div className="mt-3 border-t border-line pt-3">
                  <ul className="space-y-1 text-xs">
                    {versions.map((v) => (
                      <li key={v.version} className="flex items-center gap-3">
                        <Badge tone={v.version === s.version ? "accent" : "neutral"}>v{v.version}</Badge>
                        <span className="tabular text-ink-3">{fmtDate(v.created_at)}</span>
                        <span className="flex-1 text-ink-2">{v.change_note}</span>
                        {v.version !== s.version && <Button size="sm" variant="ghost" onClick={() => restore(s.id, v.version)}>還原此版</Button>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
