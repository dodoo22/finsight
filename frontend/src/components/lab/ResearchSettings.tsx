"use client";

// 研究設定: the default evaluation direction and selection spec of every rule strategy, the Piotroski baseline and
// every indicator. Saved as versions by the backend (/api/lab/research-settings); experiments keep their own copy.

import { useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, Select, Tabs } from "@/components/ui";
import { api, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { DataTable } from "./common";

export type Mode = "full" | "pass" | "threshold" | "top_n" | "top_pct" | "range" | "none";
export interface Selection {
  mode: Mode; top_n?: number; top_pct?: number; threshold?: number; range?: [number, number]; require_complete?: boolean;
  origin?: string; basis?: string; reference?: string; note?: string;
}
export interface ItemSetting {
  key: string; kind?: "rules" | "piotroski" | "metric"; name: string; direction: string;
  selection: Selection; default_selection: Selection; selection_label: string; default_selection_label?: string;
  modes: Mode[]; custom: boolean; custom_note?: string;
  id?: number; version?: number;                                       // rule strategies
  category?: string; data_status?: string; unsupported_reason?: string; default_direction?: string;  // indicators
  formula?: string; valid_rule?: string; limitations?: string[] | string; missing_rule?: string;
}
export interface SettingsState {
  version: number; created_at: string | null; strategies: ItemSetting[]; piotroski: ItemSetting; metrics: ItemSetting[];
  modes: Record<Mode, string>; origins: Record<string, string>; directions: Record<string, string>;
}

export const ORIGIN_TONE: Record<string, "neutral" | "accent" | "warn" | "good"> = {
  literature: "good", strategy: "neutral", system: "warn", user: "accent", experiment: "accent",
};
const ORIGIN_SHORT: Record<string, string> = {
  literature: "文獻依據", strategy: "策略定義", system: "系統研究預設", user: "使用者設定", experiment: "本次實驗覆寫",
};
const KIND_LABEL: Record<string, string> = { rules: "規則策略", piotroski: "學術基準", metric: "財務指標" };

export function OriginBadge({ s }: { s?: Selection | null }) {
  if (!s?.origin) return null;
  return (
    <span title={s.basis ?? undefined}><Badge tone={ORIGIN_TONE[s.origin] ?? "neutral"}>{ORIGIN_SHORT[s.origin] ?? s.origin}</Badge></span>
  );
}

/** Legal selection modes, mirroring the backend (metric_config.legal_modes). */
function modesFor(item: ItemSetting, direction: string): Mode[] {
  if (item.kind !== "metric") return item.modes;
  if (item.data_status && item.data_status !== "supported") return ["none"];
  return direction === "desc" || direction === "asc" ? ["top_n", "top_pct", "threshold", "range", "none"] : ["range", "none"];
}

export function SelectionEditor({ item, modes, onDone, onCancel }:
  { item: ItemSetting; modes: Record<Mode, string>; onDone: () => void; onCancel?: () => void }) {
  const s = item.selection;
  const [dir, setDir] = useState(item.direction === "range" ? "none" : item.direction);
  const [mode, setMode] = useState<Mode>(s.mode);
  const [topN, setTopN] = useState(s.top_n ?? 10);
  const [topPct, setTopPct] = useState(s.top_pct ?? 20);
  const [thr, setThr] = useState<string>(s.threshold !== undefined ? String(s.threshold) : item.kind === "piotroski" ? "8" : "");
  const [lo, setLo] = useState<string>(s.range ? String(s.range[0]) : "");
  const [hi, setHi] = useState<string>(s.range ? String(s.range[1]) : "");
  const [complete, setComplete] = useState(!!s.require_complete);
  const [note, setNote] = useState(item.custom_note ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const legal = modesFor(item, dir);
  const m = legal.includes(mode) ? mode : legal[0];
  const bad = (m === "range" && (lo === "" || hi === "" || Number(lo) >= Number(hi))) || (m === "threshold" && thr === "");

  async function save(reset: boolean) {
    setBusy(true); setErr(null);
    const selection: Selection = { mode: m };
    if (m === "top_n") selection.top_n = topN;
    if (m === "top_pct") selection.top_pct = topPct;
    if (m === "threshold") selection.threshold = Number(thr);
    if (m === "range") selection.range = [Number(lo), Number(hi)];
    if (item.kind === "rules") selection.require_complete = complete;
    try {
      await post("/api/lab/research-settings", reset ? { key: item.key, reset: true }
        : { key: item.key, selection, note, ...(item.kind === "metric" ? { direction: dir } : {}) });
      onDone();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="rounded-lg bg-well p-4">
      <div className="mb-1 text-[13px] font-medium">「{item.name}」的預設研究設定</div>
      <p className="mb-3 text-[12px] text-ink-3">
        系統預設：{item.default_selection_label ?? "—"}（{ORIGIN_SHORT[item.default_selection?.origin ?? ""] ?? "—"}
        {item.default_selection?.basis ? `：${item.default_selection.basis}` : ""}）。修改會另存新版本，已完成的實驗不受影響。
      </p>
      <div className="grid gap-3 md:grid-cols-4">
        {item.kind === "metric" && (
          <Field label="評估方向">
            <Select value={dir} onChange={(e) => setDir(e.target.value)}>
              <option value="desc">高值優先</option>
              <option value="asc">低值優先</option>
              <option value="none">不設定好壞方向</option>
            </Select>
          </Field>
        )}
        <Field label="選股方式">
          <Select value={m} onChange={(e) => setMode(e.target.value as Mode)}>
            {legal.map((x) => <option key={x} value={x}>{modes[x]}</option>)}
          </Select>
        </Field>
        {m === "top_n" && <Field label="N（1–500）"><Input type="number" min={1} max={500} value={topN} onChange={(e) => setTopN(Number(e.target.value))} /></Field>}
        {m === "top_pct" && <Field label="X%（0–100）" hint="家數 = ⌈X% × 母體⌉，至少 1 家"><Input type="number" min={1} max={100} value={topPct} onChange={(e) => setTopPct(Number(e.target.value))} /></Field>}
        {m === "threshold" && (
          <Field label={item.kind === "rules" ? "評分 ≥（0–100）" : item.kind === "piotroski" ? "F-Score ≥（0–9）" : dir === "asc" ? "指標值 ≤" : "指標值 ≥"}>
            <Input type="number" value={thr} onChange={(e) => setThr(e.target.value)} />
          </Field>
        )}
        {m === "range" && (
          <>
            <Field label="下限"><Input type="number" value={lo} onChange={(e) => setLo(e.target.value)} /></Field>
            <Field label="上限"><Input type="number" value={hi} onChange={(e) => setHi(e.target.value)} /></Field>
          </>
        )}
        <Field label="說明（可留白）" className="md:col-span-2"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
      {item.kind === "rules" && (
        <label className="mt-3 flex items-center gap-2 text-[13px] text-ink-2">
          <input type="checkbox" checked={complete} onChange={(e) => setComplete(e.target.checked)} />僅納入所有條件皆可評估的企業
        </label>
      )}
      {item.kind === "metric" && dir === "none" && (
        <p className="mt-2 text-[12px] text-ink-3">不設定好壞方向時無法排名，只能「符合指定區間」或不選股；仍會做全樣本統計與五分位分析。</p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" loading={busy} disabled={busy || bad} onClick={() => save(false)}>另存新版本</Button>
        {item.custom && <Button size="sm" variant="secondary" disabled={busy} onClick={() => save(true)}>恢復預設</Button>}
        {onCancel && <Button size="sm" variant="ghost" onClick={onCancel}>取消</Button>}
        {bad && <span className="text-xs text-ink-3">{m === "range" ? "區間需填寫上下限，且下限小於上限" : "請填寫門檻"}</span>}
        {err && <span className="text-xs text-bad-ink">{err}</span>}
      </div>
    </div>
  );
}

export function useResearchSettings() {
  return useApi<SettingsState>("/api/lab/research-settings");
}

export function allItems(st: SettingsState): ItemSetting[] {
  return [...st.strategies.map((x) => ({ ...x, kind: "rules" as const })), { ...st.piotroski, kind: "piotroski" as const },
    ...st.metrics.map((x) => ({ ...x, kind: "metric" as const }))];
}

/** The settings table: one row per strategy / baseline / indicator; editing opens on demand. */
export function ResearchSettingsPanel({ details, onChanged }:
  { details?: (key: string) => React.ReactNode; onChanged?: () => void }) {
  const { data, error, reload } = useResearchSettings();
  const [group, setGroup] = useState<"all" | "rules" | "piotroski" | "metric">("all");
  const [edit, setEdit] = useState<string | null>(null);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入研究設定…" />;
  const rows = allItems(data).filter((x) => group === "all" || x.kind === group);
  const editing = edit ? allItems(data).find((x) => x.key === edit) : undefined;
  return (
    <Card title="策略與指標的預設研究設定" subtitle={`設定第 ${data.version} 版。每個項目各有評估方向與選股方式；一般使用直接採用，需要時點「編輯」。「系統研究預設」不是最佳化結果。`}>
      <div className="mb-3">
        <Tabs small value={group} onChange={setGroup} items={[{ value: "all", label: "全部" }, { value: "rules", label: "規則策略" },
          { value: "piotroski", label: "學術基準" }, { value: "metric", label: "財務指標" }]} />
      </div>
      {editing && (
        <div className="mb-4">
          <SelectionEditor key={editing.key} item={editing} modes={data.modes} onCancel={() => setEdit(null)}
            onDone={() => { setEdit(null); reload(); onChanged?.(); }} />
        </div>
      )}
      <DataTable rows={rows} rowKey={(x) => x.key} pageSize={60} cols={[
        { key: "n", label: "項目", value: (x) => x.name, render: (x) => details && x.kind === "metric"
          ? <details><summary className="cursor-pointer">{x.name}<span className="ml-1 text-xs text-ink-3">{x.category}</span></summary>{details(x.key)}</details>
          : <span>{x.name}{x.version ? <span className="ml-1 text-xs text-ink-3">v{x.version}</span> : null}</span> },
        { key: "k", label: "類型", value: (x) => x.kind ?? "", render: (x) => <span className="text-xs text-ink-3">{KIND_LABEL[x.kind ?? ""]}</span> },
        { key: "d", label: "評估方向", render: (x) => x.kind !== "metric" ? <span className="text-xs text-ink-3">分數高者優先</span>
          : x.data_status !== "supported" ? <Badge tone="warn">資料尚未支援</Badge> : data.directions[x.direction] ?? x.direction },
        { key: "s", label: "預設選股方式", render: (x) => (
          <span className="inline-flex flex-wrap items-center gap-1.5">
            <span className="text-[13px]">{x.selection_label}</span><OriginBadge s={x.selection} />
            {x.custom && <span title={x.custom_note || undefined}><Badge tone="accent">已修改</Badge></span>}
          </span>) },
        { key: "e", label: "", render: (x) => x.data_status === "unsupported" ? <span className="text-xs text-ink-3">{x.unsupported_reason ? "資料尚未支援" : ""}</span>
          : <Button size="sm" variant="ghost" onClick={() => setEdit(edit === x.key ? null : x.key)}>{edit === x.key ? "收合" : "編輯"}</Button> },
      ]} />
    </Card>
  );
}

// ---------------------------------------------------------------- strategy page: research settings of one strategy
export interface StrategyResearch {
  parent_id?: number; parent_name?: string; parent_version?: number; research_industries?: string[];
  research_industry_names?: string[]; hypothesis?: string; reason?: string; source?: string; exploratory?: boolean;
}

/** Default selection, applicable industries, source and rationale of a saved rule strategy. The strategy's
 * conditions (metrics, thresholds, weights, hard / soft, peer-relative thresholds, ranges) stay in the rule editor. */
export function StrategyResearchCard({ strategyId, research }: { strategyId: number; research?: StrategyResearch | null }) {
  const st = useResearchSettings();
  const cls = useApi<{ industries: { key: string; name: string; count: number }[] }>("/api/lab/industry/classification?summary=true");
  const [editSel, setEditSel] = useState(false);
  const [r, setR] = useState<StrategyResearch>(research ?? {});
  const [inds, setInds] = useState<string[]>(research?.research_industries ?? []);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const item = st.data?.strategies.find((x) => x.id === strategyId);
  async function saveNotes() {
    setBusy(true); setMsg(null);
    try {
      const out = await api<{ research: StrategyResearch }>(`/api/strategies/${strategyId}/research`, { method: "PUT",
        json: { source: r.source ?? "", reason: r.reason ?? "", hypothesis: r.hypothesis ?? "", research_industries: inds } });
      setR(out.research ?? {});
      setMsg({ ok: true, text: "已儲存（策略條件與版本不變）" });
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally { setBusy(false); }
  }
  return (
    <details className="mb-3 rounded-lg bg-well px-4 py-2.5 text-[13px]">
      <summary className="cursor-pointer text-ink-2">
        研究設定：{item ? <>{item.selection_label}<span className="ml-1.5 inline-flex"><OriginBadge s={item.selection} /></span></> : "載入中…"}
        {!!(r.research_industry_names ?? []).length && <span className="ml-2 text-xs text-ink-3">適用產業 {r.research_industry_names!.join("、")}</span>}
      </summary>
      <div className="mt-3 space-y-4">
        {item && st.data && (editSel
          ? <SelectionEditor item={{ ...item, kind: "rules" }} modes={st.data.modes} onCancel={() => setEditSel(false)} onDone={() => { setEditSel(false); st.reload(); }} />
          : <div className="flex flex-wrap items-center gap-2 text-ink-2">預設選股方式：{item.selection_label}<OriginBadge s={item.selection} />
              {item.custom && <Badge tone="accent">已修改</Badge>}
              <Button size="sm" variant="ghost" onClick={() => setEditSel(true)}>編輯</Button></div>)}
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="策略來源"><Input value={r.source ?? ""} onChange={(e) => setR({ ...r, source: e.target.value })} placeholder="例如：文獻、自己的投資邏輯、衍生自某策略" /></Field>
          <Field label="研究理由"><Input value={r.reason ?? ""} onChange={(e) => setR({ ...r, reason: e.target.value })} /></Field>
          <Field label="研究假說" className="md:col-span-2"><Input value={r.hypothesis ?? ""} onChange={(e) => setR({ ...r, hypothesis: e.target.value })} /></Field>
        </div>
        <div>
          <div className="mb-1.5 text-[12px] font-medium text-ink-3">適用產業（只是紀錄，不會限制策略的評估範圍；範圍請用策略的「適用範圍」設定）</div>
          <div className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto">
            {cls.data?.industries.map((i) => (
              <label key={i.key} className={`flex cursor-pointer items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] shadow-[inset_0_0_0_1px_var(--color-line-strong)] ${inds.includes(i.key) ? "bg-glass text-ink" : "text-ink-2"}`}>
                <input type="checkbox" checked={inds.includes(i.key)} onChange={(e) => setInds(e.target.checked ? [...inds, i.key] : inds.filter((k) => k !== i.key))} />{i.name}
              </label>
            ))}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" loading={busy} disabled={busy} onClick={saveNotes}>儲存研究資訊</Button>
          {msg && <span className={`text-xs ${msg.ok ? "text-ink-3" : "text-bad-ink"}`}>{msg.text}</span>}
        </div>
      </div>
    </details>
  );
}
