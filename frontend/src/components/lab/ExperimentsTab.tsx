"use client";

// 實驗紀錄: every run is stored with its full settings. View, re-run, copy settings into a form, compare, export, delete.

import { Copy, Eye, RotateCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Empty, ErrorBox, Loading, Select } from "@/components/ui";
import { del } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { KIND_LABEL, useLabJob, type Experiment, type ExperimentRow, type Kind } from "@/lib/lab";
import { BacktestResult, type BacktestResultData } from "./BacktestTab";
import { CompareResult } from "./CompareTab";
import { IndustryResult, type IndustryData } from "./IndustryStudy";
import { ConditionsResult } from "./ConditionsTab";
import { JobBar } from "./common";
import { MissingResult } from "./QualityTab";
import { WeightsResult } from "./WeightsTab";

export function ExperimentView({ exp }: { exp: Experiment }) {
  // the stored result's shape is decided by its kind
  const e = exp as Experiment<never>;
  switch (exp.kind) {
    case "backtest": return <BacktestResult exp={e as Experiment<BacktestResultData>} />;
    case "compare": return <CompareResult exp={e} />;
    case "conditions": return <ConditionsResult exp={e} />;
    case "weights": return <WeightsResult exp={e} />;
    case "missing": return <MissingResult exp={e} />;
    case "industry": return <IndustryResult exp={e as Experiment<IndustryData>} />;
  }
}

function Viewer({ id }: { id: number }) {
  const { data, error } = useApi<Experiment>(`/api/lab/experiments/${id}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入實驗…" />;
  return <ExperimentView exp={data} />;
}

function summaryText(e: ExperimentRow): string {
  const s = e.summary as Record<string, unknown>;
  const n = (v: unknown, d = 2) => (typeof v === "number" ? v.toFixed(d) : "—");
  switch (e.kind) {
    case "backtest": return `${s.ok}/${s.periods} 期・平均報酬 ${n(s.mean_total_return_pct)}%・平均 ρ ${n(s.mean_spearman, 3)}`;
    case "compare": return ((s.strategies as { name: string; selected: number | null; total_return_pct: number | null }[]) ?? [])
      .map((x) => `${x.name} ${x.selected ?? "—"} 家／${n(x.total_return_pct)}%`).join("；");
    case "conditions": return `${s.variants} 個設定・原始入選 ${s.base_selected ?? "—"} 家`;
    case "weights": return `${s.population} 家・模擬 ${s.mc_n ?? 0} 次・前 N 重疊 ${n(s.mc_top_overlap, 3)}`;
    case "missing": return `${s.population} 家・有缺失 ${s.with_missing} 家`;
    case "industry": return `${((s.industries as string[]) ?? []).join("、")}・${s.periods} 期・${s.items} 項・${s.tests} 次檢定`;
  }
}

/** Flatten params to "a.b.c" → value for side-by-side comparison. */
function flat(o: unknown, prefix = "", out: Record<string, string> = {}) {
  if (o && typeof o === "object" && !Array.isArray(o)) {
    for (const [k, v] of Object.entries(o)) {
      if (k === "definition" && v && typeof v === "object") { out[prefix + k] = "（策略定義）"; continue; }
      flat(v, prefix + k + ".", out);
    }
  } else out[prefix.replace(/\.$/, "")] = JSON.stringify(o);
  return out;
}

function CompareExperiments({ ids, onClose }: { ids: number[]; onClose: () => void }) {
  const a = useApi<Experiment>(`/api/lab/experiments/${ids[0]}`);
  const b = useApi<Experiment>(`/api/lab/experiments/${ids[1]}`);
  if (a.error || b.error) return <ErrorBox>{a.error ?? b.error}</ErrorBox>;
  if (!a.data || !b.data) return <Loading label="載入實驗…" />;
  const pa = flat(a.data.params), pb = flat(b.data.params);
  const sa = flat(a.data.summary), sb = flat(b.data.summary);
  const keys = [...new Set([...Object.keys(pa), ...Object.keys(pb)])].sort();
  const skeys = [...new Set([...Object.keys(sa), ...Object.keys(sb)])].sort();
  const row = (k: string, x?: string, y?: string, diffOnly = false) => (x === y && diffOnly ? null : (
    <tr key={k} className="border-t border-line">
      <td className="py-1.5 pr-3 font-mono text-[12px] text-ink-3">{k}</td>
      <td className={`py-1.5 pr-3 ${x !== y ? "font-medium" : "text-ink-2"}`}>{x ?? "—"}</td>
      <td className={`py-1.5 ${x !== y ? "font-medium" : "text-ink-2"}`}>{y ?? "—"}</td>
    </tr>
  ));
  return (
    <Card title="實驗比較" subtitle="設定只列出不同的項目；結果摘要全部列出。" actions={<Button size="sm" variant="ghost" onClick={onClose}>關閉</Button>}>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead><tr>
            <th className="py-1.5 text-left text-xs font-medium text-ink-3">項目</th>
            <th className="py-1.5 text-left text-xs font-medium text-ink-3">#{a.data.id} {a.data.name}（{KIND_LABEL[a.data.kind]}）</th>
            <th className="py-1.5 text-left text-xs font-medium text-ink-3">#{b.data.id} {b.data.name}（{KIND_LABEL[b.data.kind]}）</th>
          </tr></thead>
          <tbody>
            <tr><td colSpan={3} className="pt-3 text-xs font-medium text-ink-3">設定差異</td></tr>
            {keys.map((k) => row(k, pa[k], pb[k], true))}
            {keys.every((k) => pa[k] === pb[k]) && <tr><td colSpan={3} className="py-1.5 text-ink-3">設定完全相同</td></tr>}
            <tr><td colSpan={3} className="pt-3 text-xs font-medium text-ink-3">結果摘要</td></tr>
            {skeys.map((k) => row(k, sa[k], sb[k]))}
            <tr><td colSpan={3} className="pt-3 text-xs font-medium text-ink-3">資料</td></tr>
            {row("data_source", a.data.meta.data_source_label, b.data.meta.data_source_label)}
            {row("company_count", String(a.data.meta.company_count), String(b.data.meta.company_count))}
            {row("seed", String(a.data.seed ?? "—"), String(b.data.seed ?? "—"))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function ExperimentsTab({ openId, onOpenId, onCopy }:
  { openId: number | null; onOpenId: (id: number | null) => void; onCopy: (kind: Kind, params: Record<string, unknown>) => void }) {
  const [kind, setKind] = useState<string>("");
  const list = useApi<{ experiments: ExperimentRow[] }>(`/api/lab/experiments${kind ? `?kind=${kind}` : ""}`);
  const [picked, setPicked] = useState<number[]>([]);
  const [comparing, setComparing] = useState(false);
  const job = useLabJob();

  async function rerun(e: ExperimentRow) {
    const full = await fetch(`/api/lab/experiments/${e.id}`).then((r) => r.json()) as Experiment;
    const id = await job.start(e.kind, `${e.name}（重新執行）`, full.params);
    list.reload();
    if (id) onOpenId(id);
  }
  async function copy(e: ExperimentRow) {
    const full = await fetch(`/api/lab/experiments/${e.id}`).then((r) => r.json()) as Experiment;
    onCopy(e.kind, full.params);
  }
  async function remove(e: ExperimentRow) {
    if (!window.confirm(`刪除實驗「${e.name}」？此動作無法復原。`)) return;
    await del(`/api/lab/experiments/${e.id}`);
    if (openId === e.id) onOpenId(null);
    setPicked(picked.filter((x) => x !== e.id));
    list.reload();
  }

  return (
    <div className="space-y-5">
      <Card title="實驗紀錄" subtitle="每次執行自動儲存名稱、時間、資料來源、樣本、期間、策略版本與完整定義、評分方式、權重、參數、隨機種子與原始結果。"
        actions={
          <div className="flex items-center gap-2">
            <Select className="h-8 text-xs" value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">全部類型</option>
              {Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
            <Button size="sm" disabled={picked.length !== 2} onClick={() => setComparing(true)}>比較勾選的 2 個實驗</Button>
          </div>
        }>
        <div className="mb-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
        {list.error && <ErrorBox>{list.error}</ErrorBox>}
        {!list.data && !list.error && <Loading />}
        {list.data && list.data.experiments.length === 0 && <Empty>還沒有實驗紀錄。到其他分頁設定參數並執行後，結果會自動存在這裡。</Empty>}
        {list.data && list.data.experiments.length > 0 && (
          <div className="max-h-[460px] overflow-auto rounded-lg border border-line">
            <table className="w-full text-[13px]">
              <thead><tr className="text-left text-xs text-ink-3">
                <th className="px-3 py-2 font-medium">比較</th><th className="px-3 py-2 font-medium">#</th><th className="px-3 py-2 font-medium">名稱</th>
                <th className="px-3 py-2 font-medium">類型</th><th className="px-3 py-2 font-medium">策略</th><th className="px-3 py-2 font-medium">摘要</th>
                <th className="px-3 py-2 font-medium">時間</th><th className="px-3 py-2" />
              </tr></thead>
              <tbody>
                {list.data.experiments.map((e) => (
                  <tr key={e.id} className={`border-t border-line ${openId === e.id ? "bg-well" : "hover:bg-well/60"}`}>
                    <td className="px-3 py-2"><input type="checkbox" aria-label={`勾選實驗 ${e.id}`} checked={picked.includes(e.id)}
                      onChange={(ev) => setPicked(ev.target.checked ? [...picked, e.id].slice(-2) : picked.filter((x) => x !== e.id))} /></td>
                    <td className="tabular px-3 py-2 text-ink-3">{e.id}</td>
                    <td className="px-3 py-2"><button type="button" className="text-left hover:underline" onClick={() => onOpenId(e.id)}>{e.name}</button></td>
                    <td className="px-3 py-2"><Badge>{e.kind_label}</Badge></td>
                    <td className="max-w-[220px] truncate px-3 py-2 text-ink-2" title={e.strategies.join("、")}>{e.strategies.join("、")}</td>
                    <td className="max-w-[320px] truncate px-3 py-2 text-xs text-ink-2" title={summaryText(e)}>{summaryText(e)}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-ink-3">{new Date(e.created_at).toLocaleString("zh-TW")}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      <Button size="sm" variant="ghost" onClick={() => onOpenId(e.id)} title="查看"><Eye className="h-3.5 w-3.5" /></Button>
                      <Button size="sm" variant="ghost" onClick={() => rerun(e)} disabled={job.running} title="以相同設定重新執行"><RotateCw className="h-3.5 w-3.5" /></Button>
                      <Button size="sm" variant="ghost" onClick={() => copy(e)} title="複製設定到參數表單"><Copy className="h-3.5 w-3.5" /></Button>
                      <Button size="sm" variant="ghost" onClick={() => remove(e)} title="刪除"><Trash2 className="h-3.5 w-3.5" /></Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {comparing && picked.length === 2 && <CompareExperiments ids={picked} onClose={() => setComparing(false)} />}
      {openId !== null && <Viewer key={openId} id={openId} />}
    </div>
  );
}
