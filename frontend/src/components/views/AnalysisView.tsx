"use client";

import { Play, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { ResultsTable, type ResultRow } from "@/components/results/ResultsTable";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, Select, SimNotice, StatusBadge } from "@/components/ui";
import { post } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { logEvent } from "@/lib/providers";
import type { Classification, StrategySummary } from "@/lib/types";

interface Run {
  id: number; strategy_id: number | null; strategy_name: string; strategy_version: number; run_at: string;
  dataset_label: string;
  summary: { counts: Record<Classification, number>; universe_size: number;
             condition_stats: { id: string; label: string; type: string; pass: number; fail: number; missing: number }[] };
  results: ResultRow[];
}

export function AnalysisView() {
  const params = useSearchParams();
  const router = useRouter();
  const runId = params.get("run");
  const strategies = useApi<{ strategies: StrategySummary[] }>("/api/strategies");
  const run = useApi<Run>(runId ? `/api/runs/${runId}` : null);
  const watch = useApi<{ items: { code: string }[] }>("/api/watchlist");
  const watchSet = useMemo(() => new Set((watch.data?.items ?? []).map((i) => i.code)), [watch.data]);
  const [selected, setSelected] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function execute(id: number) {
    setRunning(true);
    setErr(null);
    try {
      const r = await post<{ id: number }>(`/api/strategies/${id}/run`, {});
      logEvent("strategy_run", { strategy_id: id, run_id: r.id });
      router.push(`/analysis?run=${r.id}`);
    } catch (e) { setErr((e as Error).message); } finally { setRunning(false); }
  }

  const r = run.data;
  const sid = r?.strategy_id ?? (selected ? Number(selected) : null);

  return (
    <div className="mx-auto max-w-[1500px] p-6">
      <PageHeader title="財報分析結果"
        description={r ? <span className="flex flex-wrap items-center gap-2">
          策略「{r.strategy_name}」v{r.strategy_version}・執行於 {fmtDate(r.run_at)}・資料 {r.dataset_label}
          {r.dataset_label.includes("模擬") && <SimNotice />}
        </span> : "選擇一套策略執行分析，或從分析紀錄開啟過去的結果。"}
        actions={<div className="flex items-center gap-2">
          <Select value={selected || (r?.strategy_id?.toString() ?? "")} onChange={(e) => setSelected(e.target.value)} className="w-56">
            <option value="">選擇策略…</option>
            {strategies.data?.strategies.map((s) => <option key={s.id} value={s.id}>{s.name}（v{s.version}）</option>)}
          </Select>
          <Button variant="primary" loading={running} disabled={!sid} onClick={() => sid && execute(sid)}>
            {r && (!selected || Number(selected) === r.strategy_id) ? <><RefreshCw className="h-3.5 w-3.5" />重新執行</> : <><Play className="h-3.5 w-3.5" />執行</>}
          </Button>
          {r?.strategy_id && <Link href={`/strategies/${r.strategy_id}`}><Button>編輯策略</Button></Link>}
        </div>} />
      {err && <div className="mb-3"><ErrorBox>{err}</ErrorBox></div>}
      {!runId ? <Empty>尚未選擇分析。請在右上角選擇策略並執行。</Empty> : run.error ? <ErrorBox>{run.error}</ErrorBox> : !r ? <Loading /> : (
        <>
          <div className="mb-4 grid grid-cols-1 gap-3 lg:grid-cols-[1fr_2fr]">
            <Card title="判定結果" subtitle={`適用範圍 ${r.summary.universe_size} 家`}>
              <div className="grid grid-cols-2 gap-2">
                {(["full", "partial", "insufficient", "fail"] as const).map((k) => (
                  <div key={k} className="rounded-xl border border-line px-3 py-2">
                    <StatusBadge status={k} />
                    <div className="tabular mt-1 text-xl font-semibold">{r.summary.counts[k]}</div>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[12px] leading-relaxed text-ink-3">
                完全符合＝硬性與軟性條件皆達標；部分符合＝硬性通過、軟性未全達標；資料不足＝無硬性條件不通過但有項目無法判斷；
                不符合＝硬性條件未通過。評分只計入有資料的軟性條件（無軟性條件時為硬性條件通過比例）。
              </p>
            </Card>
            <Card title="各條件達成情況" subtitle="單獨套用時的家數（符合 / 未符合 / 資料不足）">
              <ul className="space-y-1.5">
                {r.summary.condition_stats.map((c) => {
                  const total = c.pass + c.fail + c.missing || 1;
                  return (
                    <li key={c.id} className="grid grid-cols-[1fr_200px_110px] items-center gap-3 text-xs">
                      <span className="truncate text-ink-2"><Badge tone="outline" className="mr-1">{c.type === "hard" ? "硬" : "軟"}</Badge>{c.label}</span>
                      <div className="flex h-2 overflow-hidden rounded-full bg-well" title={`符合 ${c.pass}、未符合 ${c.fail}、資料不足 ${c.missing}`}>
                        <div style={{ width: `${(c.pass / total) * 100}%`, background: "var(--color-good)" }} />
                        <div style={{ width: `${(c.fail / total) * 100}%`, background: "var(--color-bad)", marginLeft: c.pass && c.fail ? 2 : 0 }} />
                        <div style={{ width: `${(c.missing / total) * 100}%`, background: "var(--color-warn)", marginLeft: c.missing ? 2 : 0 }} />
                      </div>
                      <span className="tabular text-right text-ink-3">{c.pass} / {c.fail} / {c.missing}</span>
                    </li>
                  );
                })}
              </ul>
            </Card>
          </div>
          <ResultsTable rows={r.results} runId={r.id} watchlist={watchSet} onWatchChange={watch.reload}
            strategyParam={r.strategy_id ? `?strategy=${r.strategy_id}` : undefined} />
          <p className="mt-3 text-[12px] text-ink-3">本結果依您設定的條件由程式計算，僅供研究參考，不構成任何投資建議。</p>
        </>
      )}
    </div>
  );
}
