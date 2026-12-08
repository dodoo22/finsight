"use client";

// 條件影響分析: batch variants of one strategy (remove / threshold / trend strictness / hard↔soft / custom).
// Variants are copies; the stored strategy is never modified. A variant can be saved as a NEW strategy after confirmation.

import Link from "next/link";
import { useMemo, useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, Select } from "@/components/ui";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { num, parseList, pct, ratio, useLabJob, type Experiment, type LabMeta, type StrategyRef } from "@/lib/lab";
import { allConditions } from "@/lib/rules";
import type { Condition, StrategyDefinition } from "@/lib/types";
import { Bars, Lines, useSeriesLegend } from "./charts";
import {
  ChartFrame, CompanyLink, CompletenessNote, DataTable, DEFAULT_SELECTION, Definitions, JobBar, MethodNotes, pickPortfolio,
  PortfolioFields, ResultHeader, SelectionFields, StrategySelect, type Completeness, type PortfolioValue, type SelectionValue,
} from "./common";

interface PassRate { id: string; pass: number; fail: number; missing: number; pass_rate: number | null; missing_rate: number | null }
interface Variant {
  key: string; name: string; kind: "base" | "remove" | "type" | "threshold" | "trend" | "custom"; condition_id: string | null;
  value: number | string | null; base_value: number | string | null; error: string | null; selected_count: number; universe_size: number;
  added: string[]; removed: string[]; jaccard_vs_base: number | null; rank_changes: { code: string; base_rank: number | null; rank: number | null }[];
  pass_rates: PassRate[]; definition: StrategyDefinition;
  returns?: { total_return_pct: number | null; annualized_pct: number | null; max_drawdown_pct: number | null; volatility_pct: number | null; sharpe: number | null; invested_count: number };
  followup_next?: { year: string | null; roa: number | null; roe: number | null };
}
interface CondData { variants: Variant[]; names: Record<string, string>; with_returns: boolean; base_pass_rates: PassRate[]; dataset_as_of: string | null; latest_annual: string;
  completeness?: Completeness }

const KIND: Record<Variant["kind"], string> = { base: "原始", remove: "移除條件", type: "硬／軟互換", threshold: "門檻", trend: "趨勢嚴格度", custom: "自訂" };

function condLabel(c: Condition) {
  return c.label || c.id;
}

export function ConditionsTab({ meta, initial, onOpen }: { meta: LabMeta; initial?: Record<string, unknown>; onOpen?: (id: number) => void }) {
  const init = initial as Record<string, never> | undefined;
  const [strategy, setStrategy] = useState<StrategyRef>(init?.strategy ?? { strategy_id: meta.strategies[0]?.id });
  const [asOf, setAsOf] = useState<string>(init?.as_of ?? "");
  const [end, setEnd] = useState<string>(init?.end ?? "");
  const [selection, setSelection] = useState<SelectionValue>(init?.selection ?? DEFAULT_SELECTION);
  const [pf, setPf] = useState<PortfolioValue>(() => pickPortfolio(init));
  const v0 = (init?.variants ?? {}) as Record<string, unknown>;
  const [opts, setOpts] = useState({
    remove_each: v0.remove_each !== false, type_swap: v0.type_swap !== false, trend_variants: v0.trend_variants !== false,
    multipliers: ((v0.multipliers as number[] | undefined) ?? [0.5, 0.75, 1, 1.25, 1.5]).join(", "),
  });
  const [picked, setPicked] = useState<string[]>((v0.condition_ids as string[] | undefined) ?? []);
  const [thresholds, setThresholds] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries((v0.thresholds as Record<string, number[]> | undefined) ?? {}).map(([k, v]) => [k, v.join(", ")])));
  const [custom, setCustom] = useState<number[]>([]);
  const [name, setName] = useState("");
  const [expId, setExpId] = useState<number | null>(null);
  const job = useLabJob();

  const { data: sdef } = useApi<{ definition: StrategyDefinition }>(strategy.strategy_id ? `/api/strategies/${strategy.strategy_id}` : null);
  const leaves = sdef ? allConditions(sdef.definition.root) : [];
  const withReturns = !!asOf && !!end;
  const bad = (asOf && end && end <= asOf) || (!!end && !asOf);

  async function run() {
    const customDefs = await Promise.all(custom.map(async (id) => {
      const s = await fetch(`/api/strategies/${id}`).then((r) => r.json());
      return { name: `以「${s.name}」為變體`, definition: s.definition };
    }));
    const variants = {
      remove_each: opts.remove_each, type_swap: opts.type_swap, trend_variants: opts.trend_variants,
      multipliers: parseList(opts.multipliers), condition_ids: picked.length ? picked : undefined,
      thresholds: Object.fromEntries(Object.entries(thresholds).map(([k, v]) => [k, parseList(v)]).filter(([, v]) => (v as number[]).length)),
      custom: customDefs,
    };
    const id = await job.start("conditions", name, { strategy, as_of: asOf || null, end: end || null, selection, variants, ...pf });
    if (id) { setExpId(id); onOpen?.(id); }
  }

  return (
    <div className="space-y-5">
      <Card title="參數設定" subtitle="每個變體都是原策略的複本，重新驗證後執行；不會修改已儲存的策略。">
        <div className="grid gap-4 md:grid-cols-3 lg:grid-cols-4">
          <StrategySelect meta={meta} value={strategy} onChange={(r) => { setStrategy(r); setPicked([]); setThresholds({}); }} allowBaseline={false} />
          <Field label="選股日（可選）" hint="留白 = 使用目前最新財報，不算報酬">
            <Input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          </Field>
          <Field label="觀察期結束（可選）" hint="填寫後計算各變體的後續報酬">
            <Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          </Field>
          <SelectionFields value={selection} onChange={setSelection} />
          <PortfolioFields meta={meta} value={pf} onChange={setPf} universeOnly={!withReturns} />
        </div>
        <div className="mt-5 grid gap-5 border-t border-line pt-4 lg:grid-cols-2">
          <div className="space-y-2 text-[13px] text-ink-2">
            <div className="text-[12px] font-medium text-ink-3">實驗項目</div>
            <label className="flex items-center gap-2"><input type="checkbox" checked={opts.remove_each} onChange={(e) => setOpts({ ...opts, remove_each: e.target.checked })} />逐一移除每個條件</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={opts.type_swap} onChange={(e) => setOpts({ ...opts, type_swap: e.target.checked })} />硬性／軟性條件互換</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={opts.trend_variants} onChange={(e) => setOpts({ ...opts, trend_variants: e.target.checked })} />趨勢嚴格度（N 次中至少 k 次、允許一次下降、整體成長）</label>
            <Field label="門檻倍數（套用到非 0 的門檻；以逗號分隔）">
              <Input value={opts.multipliers} onChange={(e) => setOpts({ ...opts, multipliers: e.target.value })} />
            </Field>
            {meta.strategies.length > 1 && (
              <div>
                <div className="mb-1 text-[12px] font-medium text-ink-3">自訂變體：以其他已儲存策略作為比較</div>
                <div className="flex flex-wrap gap-2">
                  {meta.strategies.filter((s) => s.id !== strategy.strategy_id).map((s) => (
                    <label key={s.id} className="flex items-center gap-1.5 text-[12.5px]">
                      <input type="checkbox" checked={custom.includes(s.id)} onChange={(e) => setCustom(e.target.checked ? [...custom, s.id] : custom.filter((x) => x !== s.id))} />{s.name}
                    </label>
                  ))}
                </div>
              </div>
            )}
          </div>
          <div>
            <div className="mb-1 text-[12px] font-medium text-ink-3">要分析的條件（不勾 = 全部）與自訂門檻值</div>
            <div className="max-h-72 space-y-1.5 overflow-y-auto rounded-lg border border-line p-2">
              {leaves.map((c) => {
                const constant = c.kind === "compare" && c.right.type === "constant" ? c.right.value : null;
                return (
                  <div key={c.id} className="flex flex-wrap items-center gap-2 text-[13px]">
                    <input type="checkbox" checked={picked.includes(c.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, c.id] : picked.filter((x) => x !== c.id))} aria-label={condLabel(c)} />
                    <span className="min-w-0 flex-1 truncate" title={condLabel(c)}>{condLabel(c)}</span>
                    <Badge tone="outline">{c.type === "hard" ? "硬性" : "軟性"}</Badge>
                    {constant !== null && (
                      <Input className="h-7 w-40 text-xs" placeholder={`門檻 ${constant}；例：${constant === 0 ? "-1000, 1000" : `${constant * 0.5}, ${constant * 1.5}`}`}
                        value={thresholds[c.id] ?? ""} onChange={(e) => setThresholds({ ...thresholds, [c.id]: e.target.value })} />
                    )}
                  </div>
                );
              })}
              {!leaves.length && <div className="text-xs text-ink-3">載入條件中…</div>}
            </div>
            <p className="mt-1 text-xs text-ink-3">門檻為 0 的條件不會自動調整（倍數無意義），請自行輸入要測試的值。</p>
          </div>
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="實驗名稱（可留白）" className="w-64" />
          <Button variant="primary" onClick={run} loading={job.running} disabled={!!bad || !strategy.strategy_id || job.running}>執行分析</Button>
          {bad && <span className="text-xs text-bad-ink">要計算報酬需同時填選股日與結束日，且結束日晚於選股日</span>}
        </div>
        <div className="mt-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
      </Card>
      {expId && <Loader id={expId} />}
    </div>
  );
}

function Loader({ id }: { id: number }) {
  const { data, error } = useApi<Experiment<CondData>>(`/api/lab/experiments/${id}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!data) return <Loading label="載入結果…" />;
  return <ConditionsResult exp={data} />;
}

export function ConditionsResult({ exp }: { exp: Experiment<CondData> }) {
  const r = exp.result;
  const base = r.variants[0];
  const labels = useMemo(() => Object.fromEntries(allConditions(base.definition.root).map((c) => [c.id, condLabel(c)])), [base]);
  const [sel, setSel] = useState<string | null>(null);
  const sweepable = [...new Set(r.variants.filter((v) => (v.kind === "threshold" || v.kind === "trend") && v.condition_id).map((v) => v.condition_id!))];
  const [cid, setCid] = useState<string>(sweepable[0] ?? "");
  const src = exp.meta.data_source_label;
  const period = r.dataset_as_of ? `選股日 ${r.dataset_as_of}（FY${r.latest_annual}）` : `最新財報 FY${r.latest_annual}`;
  const passRows = r.base_pass_rates.map((p) => ({ name: labels[p.id] ?? p.id, pass: p.pass_rate === null ? null : p.pass_rate * 100, missing: p.missing_rate === null ? null : p.missing_rate * 100 }));
  const passLegend = useSeriesLegend(["通過率", "資料不足比例"]);
  const sweep = r.variants.filter((v) => v.condition_id === cid && (v.kind === "threshold" || v.kind === "trend") && !v.error)
    .map((v) => ({ x: typeof v.value === "number" ? v.value : String(v.value), selected: v.selected_count, ret: v.returns?.total_return_pct ?? null }))
    .sort((a, b) => (typeof a.x === "number" && typeof b.x === "number" ? a.x - b.x : typeof a.x === "number" ? -1 : 1));
  const detail = r.variants.find((v) => v.key === sel);

  return (
    <div className="space-y-5">
      <ResultHeader exp={exp} />
      <div className="rounded-lg bg-well px-4 py-2.5 text-[13px] text-ink-2">
        原始策略入選 <b className="font-medium text-ink">{base.selected_count}</b> 家（母體 {base.universe_size}）・{period}・共 {r.variants.length - 1} 個變體
        {r.with_returns && base.returns && `・原始策略總報酬 ${pct(base.returns.total_return_pct)}`}
      </div>
      <CompletenessNote c={r.completeness} asOf={r.dataset_as_of} />

      <ChartFrame title="各條件的通過率（原始策略）" unit="%" period={period} source={src} legend={passLegend} subtitle="資料不足另計，不算未通過">
        <Bars horizontal rows={passRows} x="name" series={[{ key: "pass", label: "通過率" }, { key: "missing", label: "資料不足比例" }]} yFmt={(v) => `${v.toFixed(0)}%`} height={Math.max(240, passRows.length * 40)} />
      </ChartFrame>

      <Card title="變體比較" subtitle="點擊列查看新增／移除的企業、排名變化，或另存為新策略。">
        <DataTable rows={r.variants} rowKey={(v) => v.key} onRow={(v) => setSel(v.key)} search={(v) => v.name} cols={[
          { key: "name", label: "變體", value: (v) => v.name, render: (v) => <span className={v.key === sel ? "font-medium" : undefined}>{v.name}</span> },
          { key: "kind", label: "類型", value: (v) => v.kind, render: (v) => <Badge tone={v.kind === "base" ? "accent" : "neutral"}>{KIND[v.kind]}</Badge> },
          { key: "sel", label: "入選", align: "right", value: (v) => v.selected_count, render: (v) => v.error ? <span className="text-bad-ink">{v.error}</span> : v.selected_count },
          { key: "d", label: "差異", align: "right", value: (v) => v.selected_count - base.selected_count, render: (v) => { const d = v.selected_count - base.selected_count; return d === 0 ? "0" : d > 0 ? `+${d}` : String(d); } },
          { key: "add", label: "新增", align: "right", value: (v) => v.added.length },
          { key: "rm", label: "移除", align: "right", value: (v) => v.removed.length },
          { key: "j", label: "Jaccard", align: "right", value: (v) => v.jaccard_vs_base, render: (v) => num(v.jaccard_vs_base, 3) },
          ...(r.with_returns ? [
            { key: "ret", label: "總報酬", align: "right" as const, value: (v: Variant) => v.returns?.total_return_pct, render: (v: Variant) => pct(v.returns?.total_return_pct) },
            { key: "mdd", label: "最大回撤", align: "right" as const, value: (v: Variant) => v.returns?.max_drawdown_pct, render: (v: Variant) => pct(v.returns?.max_drawdown_pct) },
            { key: "roe", label: "隔年 ROE 中位數", align: "right" as const, value: (v: Variant) => v.followup_next?.roe, render: (v: Variant) => v.followup_next?.roe === null || v.followup_next?.roe === undefined ? "—" : `${v.followup_next.roe.toFixed(2)}%` },
          ] : []),
        ]} />
      </Card>

      {detail && <VariantDetail v={detail} base={base} names={r.names} asOf={r.dataset_as_of} labels={labels} />}

      {sweepable.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-ink-3">門檻／嚴格度曲線</span>
            <Select value={cid} onChange={(e) => setCid(e.target.value)}>{sweepable.map((c) => <option key={c} value={c}>{labels[c] ?? c}</option>)}</Select>
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <ChartFrame title={`「${labels[cid] ?? cid}」設定值 vs 入選家數`} unit="家" period={period} source={src}>
              <Lines rows={sweep} x="x" series={[{ key: "selected", label: "入選家數" }]} yFmt={(v) => v.toFixed(0)} xFmt={(v) => v === "overall" ? "整體成長" : String(v)} dots />
            </ChartFrame>
            {r.with_returns && (
              <ChartFrame title={`「${labels[cid] ?? cid}」設定值 vs 總報酬`} unit="%" period={period} source={src}>
                <Lines rows={sweep} x="x" series={[{ key: "ret", label: "總報酬" }]} yFmt={(v) => `${v.toFixed(0)}%`} xFmt={(v) => v === "overall" ? "整體成長" : String(v)} dots zero />
              </ChartFrame>
            )}
          </div>
        </div>
      )}
      <Definitions keys={["pass_rate", "jaccard", "total_return", "mdd"]} />
      <MethodNotes meta={exp.meta} />
    </div>
  );
}

function VariantDetail({ v, base, names, asOf, labels }: { v: Variant; base: Variant; names: Record<string, string>; asOf: string | null; labels: Record<string, string> }) {
  const [saving, setSaving] = useState<"idle" | "confirm" | "busy">("idle");
  const [saved, setSaved] = useState<{ id: number; name: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [newName, setNewName] = useState(`${v.name}（實驗變體）`);
  const movers = v.rank_changes.filter((x) => x.base_rank !== null && x.rank !== null && x.base_rank !== x.rank)
    .sort((a, b) => Math.abs(b.base_rank! - b.rank!) - Math.abs(a.base_rank! - a.rank!)).slice(0, 15);
  const changedRates = v.pass_rates.filter((p) => { const b = base.pass_rates.find((x) => x.id === p.id); return !b || b.pass !== p.pass; });

  async function save() {
    setSaving("busy");
    setErr(null);
    try {
      const s = await post<{ id: number; name: string }>("/api/strategies", {
        name: newName, description: `由條件影響分析產生：${v.name}`, definition: v.definition, change_note: "條件影響分析另存",
      });
      setSaved(s);
      setSaving("idle");
    } catch (e) { setErr((e as Error).message); setSaving("confirm"); }
  }

  return (
    <Card title={`變體：${v.name}`} subtitle={`入選 ${v.selected_count} 家（原始 ${base.selected_count}）・Jaccard ${num(v.jaccard_vs_base, 3)}`}
      actions={v.kind !== "base" && !saved && (saving === "idle"
        ? <Button size="sm" onClick={() => setSaving("confirm")}>另存為新策略</Button>
        : null)}>
      {saving !== "idle" && !saved && (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg bg-well px-3 py-2.5 text-[13px]">
          <span className="text-ink-2">建立一個新策略（原策略不變）：</span>
          <Input value={newName} onChange={(e) => setNewName(e.target.value)} className="w-72" />
          <Button size="sm" variant="primary" onClick={save} loading={saving === "busy"}>確認建立</Button>
          <Button size="sm" variant="ghost" onClick={() => setSaving("idle")}>取消</Button>
          {err && <span className="text-bad-ink">{err}</span>}
        </div>
      )}
      {saved && <div className="mb-4 rounded-lg bg-good-soft px-3 py-2 text-[13px] text-good-ink">已建立新策略「{saved.name}」。<Link className="underline" href={`/strategies/${saved.id}`}>開啟策略</Link></div>}
      <div className="grid gap-5 lg:grid-cols-3">
        <div>
          <div className="mb-1.5 text-xs font-medium text-ink-3">新增的企業（{v.added.length}）</div>
          <div className="flex max-h-60 flex-col gap-1 overflow-y-auto text-[13px]">
            {v.added.map((c) => <CompanyLink key={c} code={c} name={names[c]} asOf={asOf} />)}
            {!v.added.length && <span className="text-ink-3">無</span>}
          </div>
        </div>
        <div>
          <div className="mb-1.5 text-xs font-medium text-ink-3">移除的企業（{v.removed.length}）</div>
          <div className="flex max-h-60 flex-col gap-1 overflow-y-auto text-[13px]">
            {v.removed.map((c) => <CompanyLink key={c} code={c} name={names[c]} asOf={asOf} />)}
            {!v.removed.length && <span className="text-ink-3">無</span>}
          </div>
        </div>
        <div>
          <div className="mb-1.5 text-xs font-medium text-ink-3">排名變化最大的企業</div>
          <div className="max-h-60 space-y-1 overflow-y-auto text-[13px]">
            {movers.map((m) => (
              <div key={m.code} className="flex items-center justify-between gap-2">
                <CompanyLink code={m.code} name={names[m.code]} asOf={asOf} />
                <span className="tabular text-ink-2">{m.base_rank} → {m.rank}</span>
              </div>
            ))}
            {!movers.length && <span className="text-ink-3">排名沒有變化</span>}
          </div>
        </div>
      </div>
      {changedRates.length > 0 && v.kind !== "base" && (
        <div className="mt-4 text-[13px] text-ink-2">
          <div className="mb-1 text-xs font-medium text-ink-3">通過率有變化的條件</div>
          {changedRates.map((p) => {
            const b = base.pass_rates.find((x) => x.id === p.id);
            return <div key={p.id}>{labels[p.id] ?? p.id}：{b ? ratio(b.pass_rate) : "—"} → {ratio(p.pass_rate)}</div>;
          })}
        </div>
      )}
    </Card>
  );
}
