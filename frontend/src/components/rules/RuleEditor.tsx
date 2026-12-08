"use client";

import { ChevronDown, ChevronRight, FunctionSquare, GitBranch, Plus, Trash2, TrendingUp } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Badge, Button, cn, Input, Select, Tabs } from "@/components/ui";
import { UNIT_LABEL } from "@/lib/format";
import { useMeta } from "@/lib/providers";
import {
  addChild, BENCHMARKS, COUNT_REQUIREMENTS, DIRECTIONS, newCompare, newGroup, newTrend, OPERATORS, TRANSFORMS, updateNode,
} from "@/lib/rules";
import type {
  CompareCondition, Condition, Group, Issue, LeftOperand, MetricDef, RightOperand, RuleNode, StrategyDefinition,
  CountCondition, TrendCondition,
} from "@/lib/types";

export type CondStats = Record<string, { pass: number; fail: number; missing: number }>;

interface Ctx {
  def: StrategyDefinition;
  onChange: (d: StrategyDefinition) => void;
  stats?: CondStats;
  universe?: number;
  issues: Issue[];
}

export function RuleEditor({ definition, onChange, stats, universe, issues = [] }: {
  definition: StrategyDefinition; onChange: (d: StrategyDefinition) => void; stats?: CondStats; universe?: number; issues?: Issue[];
}) {
  const ctx: Ctx = { def: definition, onChange, stats, universe, issues };
  return <GroupView node={definition.root} ctx={ctx} depth={0} />;
}

function GroupView({ node, ctx, depth }: { node: Group; ctx: Ctx; depth: number }) {
  const set = (patch: Partial<Group>) => ctx.onChange(updateNode(ctx.def, node.id, (n) => ({ ...(n as Group), ...patch })));
  const isRoot = depth === 0;
  return (
    <div className={cn("rounded-xl", !isRoot && "border border-line bg-well/60 p-2")}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {!isRoot && <GitBranch className="h-3.5 w-3.5 text-ink-3" />}
        <span className="text-xs text-ink-3">{isRoot ? "所有條件以" : "群組："}</span>
        <Tabs small value={node.logic} onChange={(l) => set({ logic: l })}
          items={[{ value: "AND" as const, label: "AND 全部符合" }, { value: "OR" as const, label: "OR 任一符合" }]} />
        <label className="flex items-center gap-1 text-xs text-ink-2">
          <input type="checkbox" checked={!!node.negate} onChange={(e) => set({ negate: e.target.checked })} />
          NOT（結果反轉）
        </label>
        {!isRoot && (
          <Input value={node.label ?? ""} placeholder="群組名稱（選填）" onChange={(e) => set({ label: e.target.value || null })}
            className="h-7 w-48 text-xs" />
        )}
        <div className="ml-auto flex gap-1">
          {!isRoot && (
            <Button size="sm" variant="ghost" onClick={() => ctx.onChange(updateNode(ctx.def, node.id, () => null))} title="刪除群組">
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </div>
      <div className="space-y-2">
        {node.children.length === 0 && (
          <div className="rounded-lg border border-dashed border-line-strong px-3 py-4 text-center text-xs text-ink-3">
            尚無條件。可從下方新增，或在左側以自然語言描述。
          </div>
        )}
        {node.children.map((ch) =>
          ch.kind === "group" ? <GroupView key={ch.id} node={ch} ctx={ctx} depth={depth + 1} /> : <ConditionView key={ch.id} cond={ch} ctx={ctx} />,
        )}
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Button size="sm" onClick={() => ctx.onChange(addChild(ctx.def, node.id, newCompare()))}><Plus className="h-3.5 w-3.5" />比較條件</Button>
        <Button size="sm" onClick={() => ctx.onChange(addChild(ctx.def, node.id, newTrend()))}><TrendingUp className="h-3.5 w-3.5" />趨勢條件</Button>
        {depth < 4 && (
          <Button size="sm" onClick={() => ctx.onChange(addChild(ctx.def, node.id, newGroup(node.logic === "AND" ? "OR" : "AND")))}>
            <GitBranch className="h-3.5 w-3.5" />巢狀群組
          </Button>
        )}
      </div>
    </div>
  );
}

function MetricSelect({ value, onChange, frequency }: { value: string; onChange: (v: string) => void; frequency: string }) {
  const { metrics } = useMeta();
  const groups: Record<string, MetricDef[]> = {};
  for (const m of metrics) if (m.frequencies.includes(frequency as "annual")) (groups[m.category] ??= []).push(m);
  return (
    <Select value={value} onChange={(e) => onChange(e.target.value)} className="w-44">
      {!metrics.some((m) => m.key === value) && <option value={value}>{value || "選擇指標"}</option>}
      {Object.entries(groups).map(([cat, ms]) => (
        <optgroup key={cat} label={cat}>
          {ms.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}
        </optgroup>
      ))}
    </Select>
  );
}

function LeftEditor({ op, onChange, allowTransform = true }: { op: LeftOperand; onChange: (o: LeftOperand) => void; allowTransform?: boolean }) {
  const freq = op.frequency ?? "annual";
  const tr = op.transform ?? "value";
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Select value={op.type} className="w-20" onChange={(e) => onChange(e.target.value === "formula"
        ? { type: "formula", expression: op.type === "metric" ? op.metric : "net_income / revenue * 100", unit: "none", frequency: freq, transform: tr, periods: op.periods }
        : { type: "metric", metric: "roe", frequency: freq, transform: tr, periods: op.periods })}>
        <option value="metric">指標</option>
        <option value="formula">公式</option>
      </Select>
      {op.type === "metric" ? (
        <MetricSelect value={op.metric} frequency={freq} onChange={(metric) => onChange({ ...op, metric })} />
      ) : (
        <>
          <Input value={op.expression} onChange={(e) => onChange({ ...op, expression: e.target.value })}
            className="w-64 font-mono text-xs" placeholder="例：operating_cash_flow / net_income" title="允許：指標代碼、+ − × ÷、括號、abs/min/max/lag(運算式, 期數)" />
          <Select value={op.unit ?? "none"} onChange={(e) => onChange({ ...op, unit: e.target.value })} className="w-20">
            <option value="none">無單位</option><option value="percent">%</option><option value="times">倍</option><option value="twd_k">千元</option>
          </Select>
        </>
      )}
      <Select value={freq} className="w-16" onChange={(e) => onChange({ ...op, frequency: e.target.value as "annual" })}>
        <option value="annual">年</option>
        <option value="quarterly">季</option>
      </Select>
      {allowTransform && (
        <Select value={tr} className="w-28" onChange={(e) => {
          const t = e.target.value as LeftOperand["transform"];
          onChange({ ...op, transform: t, periods: t === "value" ? null : op.periods ?? 3 });
        }}>
          {TRANSFORMS.map((t) => <option key={t.v} value={t.v}>{t.label}</option>)}
        </Select>
      )}
      {allowTransform && tr !== "value" && (
        <span className="flex items-center gap-1 text-xs text-ink-3">
          N=<Input type="number" min={1} max={10} value={op.periods ?? 3} className="w-14"
            onChange={(e) => onChange({ ...op, periods: Number(e.target.value) || 1 })} />
          {freq === "annual" ? "年" : "季"}
        </span>
      )}
    </div>
  );
}

function RightEditor({ cond, onChange, unit }: { cond: CompareCondition; onChange: (c: CompareCondition) => void; unit: string | null }) {
  const r = cond.right;
  const setRight = (right: RightOperand) => onChange({ ...cond, right });
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Select value={r.type} className="w-24" onChange={(e) => {
        const t = e.target.value;
        if (t === "constant") setRight({ type: "constant", value: 0 });
        else if (t === "benchmark") setRight({ type: "benchmark", benchmark: "industry_median", multiplier: 1 });
        else setRight({ type: "metric", metric: "roa", frequency: cond.left.frequency ?? "annual" });
      }}>
        <option value="constant">數值</option>
        <option value="benchmark">比較基準</option>
        <option value="metric">另一指標</option>
      </Select>
      {r.type === "constant" && (
        <>
          <Input type="number" step="any" value={Number.isFinite(r.value) ? r.value : 0} className="w-24 tabular"
            onChange={(e) => setRight({ type: "constant", value: Number(e.target.value) })} />
          {cond.operator === "between" && (
            <>
              <span className="text-xs text-ink-3">至</span>
              <Input type="number" step="any" value={cond.upper ?? 0} className="w-24 tabular"
                onChange={(e) => onChange({ ...cond, upper: Number(e.target.value) })} />
            </>
          )}
          {unit && <span className="text-xs text-ink-3">{UNIT_LABEL[unit] ?? ""}</span>}
        </>
      )}
      {r.type === "benchmark" && (
        <>
          <Select value={r.benchmark} className="w-36" onChange={(e) => {
            const b = BENCHMARKS.find((x) => x.v === e.target.value)!;
            setRight({ ...r, benchmark: b.v, percentile: b.needs === "percentile" ? r.percentile ?? 75 : null, periods: b.needs === "periods" ? r.periods ?? 5 : null });
          }}>
            {BENCHMARKS.map((b) => <option key={b.v} value={b.v}>{b.label}</option>)}
          </Select>
          {r.benchmark.endsWith("percentile") && (
            <span className="flex items-center gap-1 text-xs text-ink-3">第<Input type="number" min={0} max={100} value={r.percentile ?? 75} className="w-14"
              onChange={(e) => setRight({ ...r, percentile: Number(e.target.value) })} />百分位</span>
          )}
          {r.benchmark.startsWith("self_history") && (
            <span className="flex items-center gap-1 text-xs text-ink-3">過去<Input type="number" min={1} max={10} value={r.periods ?? 5} className="w-14"
              onChange={(e) => setRight({ ...r, periods: Number(e.target.value) })} />期</span>
          )}
          <span className="flex items-center gap-1 text-xs text-ink-3">×<Input type="number" step="0.05" min={0.05} value={r.multiplier ?? 1} className="w-16"
            onChange={(e) => setRight({ ...r, multiplier: Number(e.target.value) || 1 })} /></span>
        </>
      )}
      {(r.type === "metric" || r.type === "formula") && (
        <LeftEditor op={r as LeftOperand} onChange={(o) => setRight(o)} />
      )}
    </div>
  );
}

function StatChip({ id, ctx }: { id: string; ctx: Ctx }) {
  const s = ctx.stats?.[id];
  if (!s) return null;
  return (
    <span className="tabular text-[12px] text-ink-3" title="單獨套用此條件時（以策略適用範圍計）的符合 / 未符合 / 資料不足家數">
      <span className="text-good-ink">{s.pass}</span> / <span className="text-bad-ink">{s.fail}</span>
      {s.missing > 0 && <> / <span className="text-warn-ink">{s.missing}</span></>}
    </span>
  );
}

function ConditionView({ cond, ctx }: { cond: Condition; ctx: Ctx }) {
  const [open, setOpen] = useState(false);
  const { byKey } = useMeta();
  const set = (c: Condition) => ctx.onChange(updateNode(ctx.def, cond.id, () => c));
  const remove = () => ctx.onChange(updateNode(ctx.def, cond.id, () => null));
  const unit = cond.left.type === "metric"
    ? (["cagr", "pct_change"].includes(cond.left.transform ?? "") ? "percent" : byKey[cond.left.metric]?.unit ?? null)
    : (cond.left.unit && cond.left.unit !== "none" ? cond.left.unit : null);
  const myIssues = ctx.issues.filter((i) => i.condition_id === cond.id);

  return (
    <div className={cn("rounded-xl border bg-glass-2 px-2.5 py-2",
      myIssues.some((i) => i.level === "error") ? "border-bad" : "border-line")}>
      <div className="flex flex-wrap items-center gap-1.5">
        <Select value={cond.type} className={cn("w-[72px] font-medium", cond.type === "hard" ? "text-ink" : "text-accent")}
          onChange={(e) => set({ ...cond, type: e.target.value as "hard" })} title="硬性：必須滿足；軟性：只影響評分">
          <option value="hard">硬性</option>
          <option value="soft">軟性</option>
        </Select>
        {cond.type === "soft" && (
          <span className="flex items-center gap-1 text-xs text-ink-3">權重
            <Input type="number" min={0.1} step={0.5} value={cond.weight ?? 1} className="w-14"
              onChange={(e) => set({ ...cond, weight: Number(e.target.value) || 1 })} />
          </span>
        )}
        {cond.kind === "compare" ? (
          <>
            <LeftEditor op={cond.left} onChange={(left) => set({ ...cond, left, label: null })} />
            <Select value={cond.operator} className="w-16" onChange={(e) => set({ ...cond, operator: e.target.value as CompareCondition["operator"], upper: e.target.value === "between" ? cond.upper ?? 100 : cond.upper, label: null })}>
              {OPERATORS.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
            </Select>
            <RightEditor cond={cond} unit={unit} onChange={(c) => set({ ...c, label: null })} />
          </>
        ) : cond.kind === "count" ? (
          <CountEditor cond={cond} onChange={(c) => set({ ...c, label: null })} />
        ) : (
          <TrendEditor cond={cond} onChange={(c) => set({ ...c, label: null })} />
        )}
        <div className="ml-auto flex items-center gap-1.5">
          <StatChip id={cond.id} ctx={ctx} />
          <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)} title="進階設定">
            {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          </Button>
          <Button size="sm" variant="ghost" onClick={remove} title="刪除條件"><Trash2 className="h-3.5 w-3.5" /></Button>
        </div>
      </div>
      {cond.label && <div className="mt-1 text-xs text-ink-2">{cond.label}</div>}
      {cond.note && <div className="mt-0.5 text-[12px] text-ink-3">AI 說明：{cond.note}</div>}
      {myIssues.map((i, k) => (
        <div key={k} className={cn("mt-1 text-[12px]", i.level === "error" ? "text-bad-ink" : "text-warn-ink")}>
          {i.level === "error" ? "錯誤" : "注意"}：{i.message}
        </div>
      ))}
      {open && (
        <div className="mt-2 grid grid-cols-1 gap-2 border-t border-line pt-2 text-xs md:grid-cols-3">
          <Labeled label="條件名稱">
            <Input value={cond.label ?? ""} placeholder="自動產生" onChange={(e) => set({ ...cond, label: e.target.value || null })} className="h-7 text-xs" />
          </Labeled>
          <Labeled label="資料不足時">
            <Select value={cond.missing_policy ?? "unknown"} className="h-7 text-xs"
              onChange={(e) => set({ ...cond, missing_policy: e.target.value as "unknown" })}>
              <option value="unknown">列為待確認（建議）</option>
              <option value="exclude">直接視為不符合</option>
            </Select>
          </Labeled>
          <Labeled label="比較期間">
            <Select value={cond.left.offset ?? 0} className="h-7 text-xs"
              onChange={(e) => set({ ...cond, left: { ...cond.left, offset: Number(e.target.value) } } as Condition)}>
              <option value={0}>最新一期</option>
              <option value={1}>前 1 期</option>
              <option value={2}>前 2 期</option>
              <option value={3}>前 3 期</option>
            </Select>
          </Labeled>
          {cond.kind === "compare" && cond.type === "soft" && (
            <Labeled label="評分容忍距離（未達標時線性扣分）">
              <Input type="number" step="any" value={cond.tolerance ?? ""} placeholder="預設 |門檻|×50%" className="h-7 text-xs"
                onChange={(e) => set({ ...cond, tolerance: e.target.value ? Number(e.target.value) : null })} />
            </Labeled>
          )}
          {cond.left.type === "metric" && byKey[cond.left.metric] && (
            <div className="md:col-span-3 flex items-start gap-1.5 rounded-lg bg-well px-2 py-1.5 text-[12px] text-ink-2">
              <FunctionSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-3" />
              <span>{byKey[cond.left.metric].name}：{byKey[cond.left.metric].formula}。{byKey[cond.left.metric].missing_rule}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function TrendEditor({ cond, onChange }: { cond: TrendCondition; onChange: (c: TrendCondition) => void }) {
  return (
    <>
      <LeftEditor op={cond.left} allowTransform={false} onChange={(left) => onChange({ ...cond, left })} />
      <span className="text-xs text-ink-3">最近</span>
      <Input type="number" min={1} max={9} value={cond.periods} className="w-14"
        onChange={(e) => onChange({ ...cond, periods: Number(e.target.value) || 1 })} />
      <span className="text-xs text-ink-3">次變化</span>
      <Select value={cond.direction} className="w-24" onChange={(e) => onChange({ ...cond, direction: e.target.value as TrendCondition["direction"] })}>
        {DIRECTIONS.map((d) => <option key={d.v} value={d.v}>{d.label}</option>)}
      </Select>
      <span className="text-xs text-ink-3">至少</span>
      <Input type="number" min={1} max={cond.periods} value={cond.min_count ?? cond.periods} className="w-14"
        onChange={(e) => { const v = Number(e.target.value); onChange({ ...cond, min_count: v >= cond.periods ? null : v }); }} />
      <span className="text-xs text-ink-3">次</span>
      {cond.left.frequency === "quarterly" && (
        <Select value={cond.basis ?? "sequential"} className="w-24" onChange={(e) => onChange({ ...cond, basis: e.target.value as "yoy" })}>
          <option value="sequential">季對季</option>
          <option value="yoy">年對年</option>
        </Select>
      )}
    </>
  );
}

const COUNT_OPS = OPERATORS.filter((o) => [">", ">=", "<", "<="].includes(o.v));

function CountEditor({ cond, onChange }: { cond: CountCondition; onChange: (c: CountCondition) => void }) {
  const app = cond.applicable_when;
  return (
    <>
      <LeftEditor op={cond.left} allowTransform={false} onChange={(left) => onChange({ ...cond, left })} />
      <Select value={cond.operator} className="w-16" onChange={(e) => onChange({ ...cond, operator: e.target.value as CountCondition["operator"] })}>
        {COUNT_OPS.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
      </Select>
      <Input type="number" step="any" value={cond.value} className="w-20" onChange={(e) => onChange({ ...cond, value: Number(e.target.value) })} />
      <span className="text-xs text-ink-3">最近</span>
      <Input type="number" min={1} max={10} value={cond.periods} className="w-14"
        onChange={(e) => onChange({ ...cond, periods: Math.max(1, Number(e.target.value) || 1) })} />
      <span className="text-xs text-ink-3">期逐期判定，</span>
      <Select value={cond.requirement} className="w-28" onChange={(e) => onChange({ ...cond, requirement: e.target.value as CountCondition["requirement"], min_count: e.target.value === "at_least" ? cond.min_count ?? cond.periods : null })}>
        {COUNT_REQUIREMENTS.map((r) => <option key={r.v} value={r.v}>{r.label}</option>)}
      </Select>
      {cond.requirement === "at_least" && (
        <>
          <Input type="number" min={1} max={cond.periods} value={cond.min_count ?? cond.periods} className="w-14"
            onChange={(e) => onChange({ ...cond, min_count: Number(e.target.value) || 1 })} />
          <span className="text-xs text-ink-3">期</span>
        </>
      )}
      {app && (
        <span className="flex w-full flex-wrap items-center gap-1.5 pl-[78px] text-xs text-ink-3">
          只計入適用期間：
          <LeftEditor op={app.left} allowTransform={false} onChange={(left) => onChange({ ...cond, applicable_when: { ...app, left } })} />
          <Select value={app.operator} className="w-16" onChange={(e) => onChange({ ...cond, applicable_when: { ...app, operator: e.target.value as CountCondition["operator"] } })}>
            {COUNT_OPS.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
          </Select>
          <Input type="number" step="any" value={app.value} className="w-20"
            onChange={(e) => onChange({ ...cond, applicable_when: { ...app, value: Number(e.target.value) } })} />
          <span>（不成立的期間標記為不適用；沒有適用期間則無法評估）</span>
        </span>
      )}
    </>
  );
}

function Labeled({ label, children }: { label: string; children: ReactNode }) {
  return <label className="flex flex-col gap-1"><span className="text-[12px] text-ink-3">{label}</span>{children}</label>;
}

export function UniverseEditor({ definition, onChange }: { definition: StrategyDefinition; onChange: (d: StrategyDefinition) => void }) {
  const { dataset } = useMeta();
  const u = definition.universe ?? { industries: [], markets: [], exclude_codes: [] };
  const sc = definition.scoring ?? { soft_mode: "linear", default_tolerance_ratio: 0.5 };
  const toggle = (arr: string[], v: string) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);
  return (
    <div className="space-y-3 text-xs">
      <div>
        <div className="mb-1 text-[12px] text-ink-3">適用產業（未選 = 全部）</div>
        <div className="flex flex-wrap gap-1">
          {(dataset?.industries ?? []).map((ind) => (
            <button key={ind} onClick={() => onChange({ ...definition, universe: { ...u, industries: toggle(u.industries, ind) } })}
              className={cn("rounded-md px-2.5 py-1 text-xs font-medium transition-colors", u.industries.includes(ind) ? "bg-pill text-on-pill" : "bg-glass-2 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line)] hover:text-ink")}>
              {ind}
            </button>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2">
          <span className="text-[12px] text-ink-3">市場</span>
          {(["上市", "上櫃"] as const).map((m) => (
            <label key={m} className="flex items-center gap-1">
              <input type="checkbox" checked={u.markets.length === 0 || u.markets.includes(m)}
                onChange={() => {
                  const cur = u.markets.length === 0 ? ["上市", "上櫃"] : u.markets;
                  const next = toggle(cur, m);
                  onChange({ ...definition, universe: { ...u, markets: next.length === 2 ? [] : next } });
                }} />{m}
            </label>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[12px] text-ink-3">軟性評分</span>
          <Select value={sc.soft_mode} className="h-7 text-xs" onChange={(e) => onChange({ ...definition, scoring: { ...sc, soft_mode: e.target.value as "linear" } })}>
            <option value="linear">線性（依差距給部分分數）</option>
            <option value="binary">二元（達標才得分）</option>
          </Select>
        </div>
        <Badge tone="outline">評分公式：Σ(權重×滿足度) ÷ Σ有資料的權重 × 100</Badge>
      </div>
    </div>
  );
}

export function nodeCount(n: RuleNode): number {
  return n.kind === "group" ? n.children.reduce((a, c) => a + nodeCount(c), 0) : 1;
}
