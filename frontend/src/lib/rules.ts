import type {
  BenchmarkKind, CompareCondition, Condition, Group, RuleNode, StrategyDefinition, Suggestion, TrendCondition,
} from "./types";

let counter = 0;
export function newId(prefix = "c"): string {
  counter += 1;
  return `${prefix}${Date.now().toString(36).slice(-4)}${counter}`;
}

export const OPERATORS = [
  { v: ">=", label: "≥" }, { v: ">", label: ">" }, { v: "<=", label: "≤" }, { v: "<", label: "<" },
  { v: "between", label: "介於" }, { v: "==", label: "=" }, { v: "!=", label: "≠" },
] as const;

export const TRANSFORMS = [
  { v: "value", label: "單期數值" }, { v: "mean", label: "N 期平均" }, { v: "median", label: "N 期中位數" },
  { v: "min", label: "N 期最小值" }, { v: "max", label: "N 期最大值" }, { v: "stdev", label: "N 期標準差" },
  { v: "cagr", label: "N 期 CAGR" }, { v: "change", label: "N 期變化量" }, { v: "pct_change", label: "N 期變化率" },
] as const;

export const BENCHMARKS: { v: BenchmarkKind; label: string; needs?: "percentile" | "periods" }[] = [
  { v: "industry_median", label: "同產業中位數" }, { v: "industry_mean", label: "同產業平均" },
  { v: "industry_percentile", label: "同產業百分位", needs: "percentile" },
  { v: "market_median", label: "全市場中位數" }, { v: "market_mean", label: "全市場平均" },
  { v: "market_percentile", label: "全市場百分位", needs: "percentile" },
  { v: "self_history_median", label: "自身歷史中位數", needs: "periods" },
  { v: "self_history_mean", label: "自身歷史平均", needs: "periods" },
  { v: "self_history_max", label: "自身歷史最大值", needs: "periods" },
  { v: "self_history_min", label: "自身歷史最小值", needs: "periods" },
];

export const DIRECTIONS = [
  { v: "increasing", label: "持續成長" }, { v: "decreasing", label: "持續下降" },
  { v: "non_decreasing", label: "未下降" }, { v: "non_increasing", label: "未上升" },
] as const;

export function emptyDefinition(): StrategyDefinition {
  return {
    root: { kind: "group", id: "root", logic: "AND", negate: false, children: [] },
    scoring: { soft_mode: "linear", default_tolerance_ratio: 0.5 },
    universe: { industries: [], markets: [], exclude_codes: [] },
  };
}

export function newCompare(metric = "roe", value = 15): CompareCondition {
  return {
    kind: "compare", id: newId(), type: "hard", weight: 1, missing_policy: "unknown",
    left: { type: "metric", metric, frequency: "annual", transform: "value", periods: null, offset: 0 },
    operator: ">=", right: { type: "constant", value },
  };
}

export function newTrend(metric = "revenue"): TrendCondition {
  return {
    kind: "trend", id: newId(), type: "hard", weight: 1, missing_policy: "unknown",
    left: { type: "metric", metric, frequency: "annual", transform: "value", periods: null, offset: 0 },
    direction: "increasing", periods: 3, min_count: null, basis: "sequential",
  };
}

export const COUNT_REQUIREMENTS = [
  { v: "all", label: "全部符合" }, { v: "majority", label: "過半數符合" }, { v: "at_least", label: "至少 K 期符合" },
] as const;

export function newGroup(logic: "AND" | "OR" = "OR"): Group {
  return { kind: "group", id: newId("g"), logic, negate: false, children: [] };
}

export function mapNode(node: RuleNode, id: string, fn: (n: RuleNode) => RuleNode | null): RuleNode | null {
  if (node.id === id) return fn(node);
  if (node.kind === "group") {
    const children = node.children.map((c) => mapNode(c, id, fn)).filter((c): c is RuleNode => c !== null);
    return { ...node, children };
  }
  return node;
}

export function updateNode(def: StrategyDefinition, id: string, fn: (n: RuleNode) => RuleNode | null): StrategyDefinition {
  const root = mapNode(def.root, id, fn) as Group;
  return { ...def, root };
}

export function addChild(def: StrategyDefinition, groupId: string, child: RuleNode): StrategyDefinition {
  return updateNode(def, groupId, (n) => (n.kind === "group" ? { ...n, children: [...n.children, child] } : n));
}

export function allConditions(node: RuleNode): Condition[] {
  if (node.kind === "group") return node.children.flatMap(allConditions);
  return [node];
}

export function findNode(node: RuleNode, id: string): RuleNode | null {
  if (node.id === id) return node;
  if (node.kind === "group") {
    for (const c of node.children) {
      const f = findNode(c, id);
      if (f) return f;
    }
  }
  return null;
}

/** Re-issue ids for nodes coming from AI/demo parse to avoid collisions. */
export function reId(node: RuleNode): RuleNode {
  if (node.kind === "group") return { ...node, id: newId("g"), children: node.children.map(reId) };
  return { ...node, id: newId() };
}

/** Apply a diagnostics suggestion patch. Only called after the user confirms it. */
export function applyPatch(def: StrategyDefinition, s: Suggestion): StrategyDefinition {
  const p = s.patch;
  return updateNode(def, p.condition_id, (n) => {
    if (n.kind === "group") return n;
    if (p.op === "set_threshold" && n.kind === "compare" && n.right.type === "constant") {
      return { ...n, right: { type: "constant", value: p.value! }, label: null };
    }
    if (p.op === "set_min_count" && n.kind === "trend") return { ...n, min_count: p.value!, label: null };
    if (p.op === "set_type") return { ...n, type: (p.type as "hard" | "soft") ?? "soft", weight: n.weight || 1 };
    return n;
  });
}
