"use client";

import { AlertTriangle, ArrowRight, Check, CornerDownLeft, Lightbulb, Play, Save, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { MeterBar } from "@/components/charts";
import { CondStats, RuleEditor, UniverseEditor } from "@/components/rules/RuleEditor";
import { Badge, Button, Card, cn, ErrorBox, Input, StatusBadge } from "@/components/ui";
import { post, put } from "@/lib/api";
import { useAsync, useDebounced } from "@/lib/hooks";
import { logEvent, useMeta } from "@/lib/providers";
import { allConditions, applyPatch, emptyDefinition, reId } from "@/lib/rules";
import type { Diagnostics, ParseResponse, RuleNode, ScreenResponse, StrategyDefinition, StrategySummary, Suggestion } from "@/lib/types";

interface ChatMsg { role: "user" | "assistant"; text: string; parse?: ParseResponse; applied?: Set<string> }

const RESEARCH_INDUSTRY: Record<string, string> = { semi_mfg: "半導體製造", ic_design: "IC 設計", food: "食品工業" };

export function StrategyBuilder({ initial }: { initial?: StrategySummary }) {
  const router = useRouter();
  const { dataset } = useMeta();
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [def, setDef] = useState<StrategyDefinition>(initial?.definition ?? emptyDefinition());
  const [savedSnapshot, setSavedSnapshot] = useState(JSON.stringify({ name: initial?.name ?? "", description: initial?.description ?? "", def: initial?.definition ?? emptyDefinition() }));
  const [strategyId, setStrategyId] = useState<number | null>(initial?.id ?? null);
  const [version, setVersion] = useState<number | null>(initial?.version ?? null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const dirty = JSON.stringify({ name, description, def }) !== savedSnapshot;

  // ------------------------------------------------------------------ live preview
  const debounced = useDebounced(def, 450);
  const hasConditions = allConditions(debounced.root).length > 0;
  const live = useAsync<{ preview: ScreenResponse; diag: Diagnostics | null }>(
    hasConditions ? JSON.stringify(debounced) : null,
    async () => {
      const p = await post<ScreenResponse>("/api/screen/preview", { definition: debounced, include_conditions: false });
      const d = p.validation.valid ? await post<Diagnostics>("/api/screen/diagnose", { definition: debounced }) : null;
      return { preview: p, diag: d };
    },
  );
  const current = hasConditions ? live.data ?? live.stale : undefined;
  const preview = current?.preview ?? null;
  const diag = current?.diag ?? null;
  const previewLoading = live.loading;

  const stats: CondStats | undefined = useMemo(() => preview?.condition_stats
    ? Object.fromEntries(preview.condition_stats.map((s) => [s.id, s])) : undefined, [preview]);

  const editCount = useRef(0);
  const onEdit = (d: StrategyDefinition) => {
    setDef(d);
    editCount.current += 1;
    logEvent("rule_edited", { strategy_id: strategyId, n_conditions: allConditions(d.root).length, edit_index: editCount.current });
  };

  async function save(): Promise<number | null> {
    setSaving(true);
    setSaveError(null);
    try {
      const body = { name: name.trim() || "未命名策略", description, definition: def };
      const s = strategyId
        ? await put<StrategySummary>(`/api/strategies/${strategyId}`, body)
        : await post<StrategySummary>("/api/strategies", body);
      setStrategyId(s.id);
      setVersion(s.version);
      setName(s.name);
      setSavedSnapshot(JSON.stringify({ name: s.name, description, def }));
      logEvent("strategy_saved", { strategy_id: s.id, version: s.version, definition: def });
      if (!strategyId) router.replace(`/strategies/${s.id}`);
      return s.id;
    } catch (e) {
      setSaveError((e as Error).message);
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function saveAndRun() {
    const id = dirty || !strategyId ? await save() : strategyId;
    if (!id) return;
    const run = await post<{ id: number }>(`/api/strategies/${id}/run`, {});
    logEvent("strategy_run", { strategy_id: id, run_id: run.id });
    router.push(`/analysis?run=${run.id}`);
  }

  const issues = preview?.validation ? [...preview.validation.errors, ...preview.validation.warnings] : [];

  return (
    <div className="grid grid-cols-1 gap-3 p-3 lg:p-4 xl:h-full xl:grid-cols-[340px_minmax(0,1fr)_340px] xl:gap-4">
      <AiPanel onAddNodes={(nodes, root) => {
        setDef((d) => ({ ...d, root: { ...d.root, logic: d.root.children.length ? d.root.logic : root ?? d.root.logic, children: [...d.root.children, ...nodes.map(reId)] } }));
      }} onSuggestName={(n) => { if (!name) setName(n); }} />

      {/* ------------------------------------------------ middle: structured editor */}
      <div className="thin-scroll min-w-0 px-1 py-1 xl:overflow-y-auto">
        {initial?.research?.parent_id && (
          <div className="mb-3 rounded-lg bg-well px-4 py-2.5 text-[13px] text-ink-2">
            <span className="font-medium">研究衍生策略</span>：改良自「{initial.research.parent_name}」第 {initial.research.parent_version} 版（原策略不受影響）
            {!!initial.research.research_industries?.length && <>・研究產業 {initial.research.research_industries.map((k) => RESEARCH_INDUSTRY[k] ?? k).join("、")}</>}
            {initial.research.exploratory && <>・探索性</>}
            {initial.research.hypothesis && <div className="mt-1 text-xs text-ink-3">假說：{initial.research.hypothesis}</div>}
          </div>
        )}
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="策略名稱" className="h-9 w-64 text-[15px] font-semibold" />
          {version && <Badge tone="outline">第 {version} 版</Badge>}
          {dirty && <Badge tone="warn">尚未儲存</Badge>}
          <div className="ml-auto flex gap-1.5">
            <Button onClick={save} loading={saving} disabled={!preview?.validation.valid && allConditions(def.root).length > 0}>
              <Save className="h-3.5 w-3.5" />{strategyId ? "儲存新版本" : "儲存策略"}
            </Button>
            <Button variant="primary" onClick={saveAndRun} disabled={!preview?.validation.valid}>
              <Play className="h-3.5 w-3.5" />執行分析
            </Button>
          </div>
        </div>
        <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="策略描述（選填）" className="mb-3 w-full" />
        {saveError && <div className="mb-3"><ErrorBox>{saveError}</ErrorBox></div>}
        <Card title="分析條件" subtitle="硬性條件決定是否入選；軟性條件依權重計算個人化評分。右側數字：單獨套用時 符合 / 未符合 / 資料不足 家數。">
          <RuleEditor definition={def} onChange={onEdit} stats={stats} universe={preview?.universe_size} issues={issues} />
        </Card>
        <Card title="適用範圍與評分" className="mt-3">
          <UniverseEditor definition={def} onChange={onEdit} />
        </Card>
        {preview?.validation && (preview.validation.errors.length > 0 || preview.validation.warnings.some((w) => !w.condition_id)) && (
          <div className="mt-3 space-y-1">
            {preview.validation.errors.filter((e) => !e.condition_id).map((e, i) => <ErrorBox key={i}>{e.message}</ErrorBox>)}
            {preview.validation.warnings.filter((w) => !w.condition_id).map((w, i) => (
              <div key={i} className="rounded-xl bg-warn-soft px-3 py-2 text-[14px] text-warn-ink">{w.message}</div>
            ))}
          </div>
        )}
      </div>

      {/* ------------------------------------------------ right: live results & impact */}
      <div className="pane thin-scroll px-5 py-5 xl:overflow-y-auto">
        <ResultsPanel preview={preview} loading={previewLoading} isSim={!!dataset?.is_simulated} />
        <ImpactPanel diag={diag} onApply={(s) => {
          setDef((d) => applyPatch(d, s));
          logEvent("suggestion_applied", { strategy_id: strategyId, suggestion: s.description, before: s.before_count, after: s.after_count });
        }} />
      </div>
    </div>
  );
}

function ResultsPanel({ preview, loading, isSim }: { preview: ScreenResponse | null; loading: boolean; isSim: boolean }) {
  if (!preview?.counts) {
    return (
      <div className="mb-4">
        <h3 className="mb-2 text-[14px] font-semibold">即時篩選結果</h3>
        <p className="text-xs text-ink-3">{loading ? "計算中…" : "新增條件後，這裡會即時顯示符合的企業數量。"}</p>
      </div>
    );
  }
  const c = preview.counts;
  const top = preview.results.filter((r) => r.classification === "full" || r.classification === "partial").slice(0, 8);
  return (
    <div className="mb-5">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-[14px] font-semibold">即時篩選結果</h3>
        <span className="text-[12px] text-ink-3">{loading ? "更新中…" : `範圍 ${preview.universe_size} 家${isSim ? "（模擬資料）" : ""}`}</span>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {([["full", "完全符合"], ["partial", "部分符合"], ["insufficient", "資料不足"], ["fail", "不符合"]] as const).map(([k, label]) => (
          <div key={k} className="rounded-xl border border-line px-3 py-2">
            <div className="flex items-center gap-1 text-[12px] text-ink-3"><StatusBadge status={k} compact />{label}</div>
            <div className="tabular mt-0.5 text-xl font-semibold">{c[k]}</div>
          </div>
        ))}
      </div>
      {top.length > 0 && (
        <ul className="mt-3 divide-y divide-line rounded-xl border border-line">
          {top.map((r) => (
            <li key={r.code} className="flex items-center gap-2 px-2.5 py-1.5 text-xs">
              <Link href={`/companies/${r.code}`} className="flex-1 truncate hover:text-accent">
                <span className="tabular text-ink-3">{r.code}</span> {r.name}
              </Link>
              <StatusBadge status={r.classification} compact />
              <span className="tabular w-10 text-right font-medium">{r.score?.toFixed(0) ?? "—"}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ImpactPanel({ diag, onApply }: { diag: Diagnostics | null; onApply: (s: Suggestion) => void }) {
  const [pending, setPending] = useState<Suggestion | null>(null);
  if (!diag) return null;
  const max = diag.universe_size;
  return (
    <div className="space-y-4">
      <div>
        <h3 className="mb-2 text-[14px] font-semibold">條件影響分析</h3>
        <ul className="space-y-2">
          {diag.individual.map((x) => {
            const loo = diag.leave_one_out.find((l) => l.id === x.id);
            return (
              <li key={x.id} className="text-xs">
                <div className="flex justify-between gap-2"><span className="truncate text-ink-2">{x.label}</span><span className="tabular text-ink-3">{x.pass}/{max}</span></div>
                <MeterBar value={x.pass} max={max} />
                {loo && loo.added > 0 && <div className="mt-0.5 text-[12px] text-ink-3">移除此條件可增加 {loo.added} 家符合</div>}
              </li>
            );
          })}
        </ul>
      </div>
      {diag.conflicts.length > 0 && (
        <div className="rounded-xl bg-warn-soft p-2.5 text-xs text-warn-ink">
          <div className="mb-1 flex items-center gap-1 font-medium"><AlertTriangle className="h-3.5 w-3.5" />條件衝突</div>
          {diag.conflicts.map((c, i) => <p key={i}>{c.message}</p>)}
        </div>
      )}
      {diag.suggestions.length > 0 && (
        <div>
          <h3 className="mb-1 flex items-center gap-1 text-[14px] font-semibold"><Lightbulb className="h-3.5 w-3.5 text-ink-3" />
            {diag.pass_count === 0 ? "目前沒有企業通過所有硬性條件，可考慮：" : "條件調整建議"}</h3>
          <p className="mb-2 text-[12px] text-ink-3">{diag.note}</p>
          <ul className="space-y-1.5">
            {diag.suggestions.slice(0, 8).map((s, i) => (
              <li key={i} className={cn("rounded-xl border px-2.5 py-2 text-xs", pending === s ? "border-accent bg-accent-soft/40" : "border-line")}>
                <div className="text-ink">{s.description}</div>
                <div className="mt-1 flex items-center justify-between text-[12px] text-ink-3">
                  <span className="tabular">通過硬性條件 {s.before_count} <ArrowRight className="inline h-3 w-3" /> {s.after_count} 家（+{s.added.length}）</span>
                  {pending !== s && <Button size="sm" variant="ghost" onClick={() => setPending(s)}>檢視</Button>}
                </div>
                {pending === s && (
                  <div className="mt-2 border-t border-line pt-2">
                    <div className="mb-1 text-[12px] text-ink-3">將新增：</div>
                    <div className="mb-2 flex flex-wrap gap-1">
                      {s.added.slice(0, 12).map((a) => <Badge key={a.code} tone="neutral">{a.code} {a.name}</Badge>)}
                      {s.added.length > 12 && <Badge tone="neutral">…等 {s.added.length} 家</Badge>}
                    </div>
                    <div className="flex gap-1.5">
                      <Button size="sm" variant="primary" onClick={() => { onApply(s); setPending(null); }}><Check className="h-3 w-3" />確認套用到草稿</Button>
                      <Button size="sm" variant="ghost" onClick={() => setPending(null)}><X className="h-3 w-3" />取消</Button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ AI panel (left column)
function AiPanel({ onAddNodes, onSuggestName }: { onAddNodes: (n: RuleNode[], rootLogic?: "AND" | "OR") => void; onSuggestName: (n: string) => void }) {
  const { dataset } = useMeta();
  const [text, setText] = useState("");
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  async function send() {
    const t = text.trim();
    if (!t) return;
    setBusy(true);
    setErr(null);
    const history = msgs.map((m) => ({ role: m.role, content: m.role === "user" ? m.text : m.parse?.understanding ?? m.text }));
    setMsgs((m) => [...m, { role: "user", text: t }]);
    setText("");
    logEvent("nl_request", { text: t });
    try {
      const p = await post<ParseResponse>("/api/ai/parse", { text: t, history });
      setMsgs((m) => [...m, { role: "assistant", text: p.understanding, parse: p, applied: new Set() }]);
      if (p.suggested_name) onSuggestName(p.suggested_name);
      logEvent("ai_rules_generated", { mode: p.mode, nodes: p.nodes, clarifications: p.clarifications.length, unsupported: p.unsupported });
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const markApplied = (i: number, key: string) => setMsgs((ms) => ms.map((m, k) => (k === i ? { ...m, applied: new Set([...(m.applied ?? []), key]) } : m)));

  return (
    <div className="pane flex min-h-0 flex-col overflow-hidden">
      <div className="border-b border-line px-4 py-3">
        <div className="flex items-center gap-2 text-[14px] font-semibold"><Sparkles className="h-4 w-4 text-accent" />以自然語言描述準則</div>
        <p className="mt-1 text-[12px] text-ink-3">
          {dataset?.ai.enabled
            ? `由 ${dataset.ai.model} 理解需求並產生條件草稿；AI 不計算任何數字，所有條件需您確認後才會加入。`
            : "示範模式：未設定 Claude API Key，使用關鍵字規則解析（非 AI），僅支援常見句型。"}
        </p>
      </div>
      <div className="max-h-[60vh] min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3 xl:max-h-none">
        {msgs.length === 0 && (
          <div className="space-y-1.5 text-xs text-ink-3">
            <p>範例：</p>
            {["找出近五年營收持續成長的企業", "ROE 必須大於 15%，且不能單純依靠高財務槓桿", "營業現金流應持續為正，負債比率不能高於同產業平均",
              "近三年毛利率不能持續下降，本益比不能明顯高於自身歷史水準", "我想找營收穩定成長的公司", "排除獲利主要來自一次性業外收益的企業"].map((ex) => (
              <button key={ex} onClick={() => setText(ex)} className="block w-full rounded-xl bg-glass-2 px-3 py-2 text-left text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line)] transition-colors hover:bg-glass-3 hover:text-ink">{ex}</button>
            ))}
          </div>
        )}
        {msgs.map((m, i) => m.role === "user" ? (
          <div key={i} className="ml-6 rounded-xl rounded-br-sm bg-pill px-3.5 py-2.5 text-[14px] text-on-pill">{m.text}</div>
        ) : (
          <div key={i} className="space-y-2 rounded-xl border border-line px-3 py-2 text-[14px]">
            <div className="flex items-center gap-1.5">
              <Badge tone={m.parse?.mode === "llm" ? "accent" : "warn"}>{m.parse?.mode === "llm" ? `AI · ${m.parse.model}` : "示範模式（非 AI）"}</Badge>
            </div>
            <p className="text-ink-2">{m.text}</p>
            {m.parse && m.parse.nodes.length > 0 && (
              <div className="rounded-lg bg-well p-2">
                <div className="mb-1 text-[12px] font-medium text-ink-3">建議條件（尚未套用）</div>
                <ul className="space-y-0.5 text-xs">
                  {m.parse.nodes.map((n) => <li key={n.id}>• {describeNode(n)}</li>)}
                </ul>
                {!m.applied?.has("main") ? (
                  <Button size="sm" variant="primary" className="mt-2" onClick={() => { onAddNodes(m.parse!.nodes, m.parse!.root_logic); markApplied(i, "main"); }}>
                    <Check className="h-3 w-3" />確認加入 {m.parse.nodes.length} 項條件
                  </Button>
                ) : <div className="mt-2 text-[12px] text-good-ink">已加入編輯器，可在中間欄修改</div>}
              </div>
            )}
            {m.parse?.clarifications.map((q) => (
              <div key={q.id} className="rounded-lg bg-warn-soft p-2">
                <div className="mb-1.5 text-xs font-medium text-ink">{q.question}</div>
                <div className="space-y-1">
                  {q.options.map((o) => (
                    <button key={o.id} disabled={m.applied?.has(q.id)}
                      onClick={() => { onAddNodes(o.nodes); markApplied(i, q.id); logEvent("clarification_answered", { question: q.question, option: o.label }); }}
                      className="block w-full rounded-lg border border-line bg-glass-2 px-2 py-1.5 text-left text-xs hover:border-accent disabled:opacity-50">
                      <div className="font-medium text-ink">{o.label}</div>
                      <div className="text-[12px] text-ink-3">{o.description}</div>
                    </button>
                  ))}
                </div>
                {m.applied?.has(q.id) && <div className="mt-1 text-[12px] text-good-ink">已套用您的選擇</div>}
              </div>
            ))}
            {m.parse && m.parse.unsupported.length > 0 && (
              <div className="text-[12px] text-warn-ink">{m.parse.unsupported.map((u, k) => <p key={k}>• {u}</p>)}</div>
            )}
            {m.parse && <p className="text-[12px] text-ink-3">{m.parse.notice}</p>}
          </div>
        ))}
        {busy && <p className="text-xs text-ink-3">解析中…</p>}
        {err && <ErrorBox>{err}</ErrorBox>}
        <div ref={endRef} />
      </div>
      <div className="border-t border-line p-3">
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send(); }}
          placeholder="例如：ROE 大於 15%，近三年毛利率不能持續下降…"
          className="w-full resize-none rounded-xl bg-glass-2 px-3 py-2.5 text-[14px] shadow-[inset_0_0_0_1px_var(--color-line-strong)] outline-none transition-shadow placeholder:text-ink-3 focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]" />
        <div className="mt-1.5 flex items-center justify-between">
          <span className="text-[12px] text-ink-3">⌘/Ctrl + Enter 送出</span>
          <Button size="sm" variant="primary" onClick={send} loading={busy} disabled={!text.trim()}><CornerDownLeft className="h-3 w-3" />解析</Button>
        </div>
      </div>
    </div>
  );
}

function describeNode(n: RuleNode): string {
  if (n.kind === "group") return `${n.negate ? "NOT " : ""}${n.label ?? "群組"}（${n.logic}：${n.children.map(describeNode).join("；")}）`;
  return `${n.type === "soft" ? "［軟性］" : "［硬性］"}${n.label ?? n.id}`;
}
