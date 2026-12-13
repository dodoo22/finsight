// Types mirror backend/app/rules/schema.py (rule schema v1.1) and API payloads.

export type Frequency = "annual" | "quarterly";
export type Transform = "value" | "mean" | "median" | "min" | "max" | "stdev" | "cagr" | "change" | "pct_change";
export type Operator = ">" | ">=" | "<" | "<=" | "==" | "!=" | "between";
export type BenchmarkKind =
  | "industry_mean" | "industry_median" | "industry_percentile"
  | "market_mean" | "market_median" | "market_percentile"
  | "self_history_mean" | "self_history_median" | "self_history_min" | "self_history_max";

export interface MetricOperand {
  type: "metric"; metric: string; frequency?: Frequency; offset?: number; transform?: Transform; periods?: number | null;
}
export interface FormulaOperand {
  type: "formula"; expression: string; unit?: string; label?: string | null; frequency?: Frequency; offset?: number;
  transform?: Transform; periods?: number | null;
}
export interface ConstantOperand { type: "constant"; value: number }
export interface BenchmarkOperand {
  type: "benchmark"; benchmark: BenchmarkKind; percentile?: number | null; periods?: number | null; multiplier?: number;
}
export type LeftOperand = MetricOperand | FormulaOperand;
export type RightOperand = ConstantOperand | BenchmarkOperand | MetricOperand | FormulaOperand;

interface CondBase {
  id: string; label?: string | null; type: "hard" | "soft"; weight?: number;
  missing_policy?: "unknown" | "exclude"; note?: string | null;
}
export interface CompareCondition extends CondBase {
  kind: "compare"; left: LeftOperand; operator: Operator; right: RightOperand; upper?: number | null; tolerance?: number | null;
}
export interface TrendCondition extends CondBase {
  kind: "trend"; left: LeftOperand; direction: "increasing" | "decreasing" | "non_decreasing" | "non_increasing";
  periods: number; min_count?: number | null; basis?: "sequential" | "yoy";
}
export interface CountApplicability { left: LeftOperand; operator: ">" | ">=" | "<" | "<="; value: number; label?: string | null }
/** Per-period test counted over the latest N periods (schema 1.1). Not-applicable periods are neither pass nor fail. */
export interface CountCondition extends CondBase {
  kind: "count"; left: LeftOperand; operator: ">" | ">=" | "<" | "<="; value: number; periods: number;
  requirement: "all" | "majority" | "at_least"; min_count?: number | null;
  applicable_when?: CountApplicability | null; min_applicable?: number;
}
export interface Group {
  kind: "group"; id: string; label?: string | null; logic: "AND" | "OR"; negate?: boolean; children: RuleNode[];
}
export type Condition = CompareCondition | TrendCondition | CountCondition;
export type RuleNode = Group | Condition;

export interface StrategyDefinition {
  schema_version?: string;
  root: Group;
  scoring?: { soft_mode: "linear" | "binary"; default_tolerance_ratio: number };
  universe?: { industries: string[]; markets: string[]; exclude_codes: string[] };
}

export interface MetricDef {
  key: string; name: string; unit: string; category: string; formula: string; higher_is_better: boolean | null;
  description: string; frequencies: Frequency[]; missing_rule: string; statement: string;
}

export interface Issue { level: string; path: string; message: string; condition_id: string | null }
export interface Validation { valid: boolean; errors: Issue[]; warnings: Issue[] }

export interface OperandValue {
  value: number | null; description: string; unit: string | null; periods: string[]; inputs: Record<string, unknown>;
  reason: string | null; reason_code: string | null; benchmark: Record<string, unknown> | null;
}
export interface LeafResult {
  id: string; label: string; kind: string; type: "hard" | "soft"; weight: number; status: "pass" | "fail" | "missing";
  raw_status: string; negated: boolean; operator: string | null; upper: number | null; direction: string | null;
  satisfaction: number | null; missing_as_fail: boolean; left: OperandValue; right: OperandValue | null;
  detail: Record<string, unknown>;
}
export type Classification = "full" | "partial" | "insufficient" | "fail";
export interface RiskFlag { code: string; level: "high" | "medium" | "info"; message: string; metric: string; period: string; value: number | null }
export interface CompanyResult {
  code: string; name: string; industry: string; market: string; is_simulated: boolean;
  classification: Classification; classification_label: string; hard_status: string;
  score: number | null; score_basis: string; score_coverage: number; low_confidence: boolean;
  passed: number; failed: number; missing: number; total: number; match_ratio: number | null;
  conditions: LeafResult[]; key_metrics: Record<string, number | null>; risk_flags: RiskFlag[]; rank?: number;
}
export interface ScreenResponse {
  universe_size: number; counts: Record<Classification, number>;
  condition_stats: { id: string; label: string; type: string; pass: number; fail: number; missing: number }[];
  results: CompanyResult[]; dataset: DatasetSummary; validation: Validation;
}
export interface DatasetSummary {
  company_count: number; industries: string[]; annual_periods: string[]; quarterly_periods: string[];
  latest_annual: string; latest_quarter: string; latest_announce_date: string | null; is_simulated: boolean;
  source: string; source_label: string; data_sources: string[];
}
export interface Suggestion {
  kind: "threshold" | "trend" | "remove"; condition_id: string; description: string; from?: number; to?: number;
  relative_change: number; before_count: number; after_count: number; added: { code: string; name: string }[];
  patch: { op: string; condition_id: string; value?: number; type?: string };
}
export interface Diagnostics {
  universe_size: number; pass_count: number;
  individual: { id: string; label: string; pass: number; fail: number; missing: number; pass_rate: number }[];
  leave_one_out: { id: string; label: string; count_without: number; added: number }[];
  most_restrictive: { id: string; label: string; count_without: number; added: number }[];
  conflicts: { ids: string[]; labels: string[]; message: string }[];
  suggestions: Suggestion[]; note: string;
}
export interface Explanation {
  summary: string; score_note: string | null; disclaimer: string;
  items: { condition_id: string; label: string; type: string; status: string; text: string;
           trace: { rule_id: string; metric: string | null; metric_name: string | null; formula: string | null;
                    left: OperandValue; right: OperandValue | null; data_source: string } }[];
}
export interface StrategySummary {
  id: number; name: string; description: string; category: string; version: number; industries: string[];
  created_at: string; updated_at: string; condition_count: number;
  last_run?: { id: number; run_at: string; counts: Record<Classification, number> } | null;
  definition?: StrategyDefinition;
  /** provenance of a strategy derived from a research study (the original strategy is never modified) */
  research?: {
    parent_id?: number; parent_name?: string; parent_version?: number; research_industries?: string[];
    research_industry_names?: string[]; hypothesis?: string; reason?: string; source?: string; exploratory?: boolean;
    created_from?: string;
  } | null;
}
export interface ParseResponse {
  mode: "llm" | "demo"; model: string | null; understanding: string; suggested_name: string; root_logic: "AND" | "OR";
  nodes: RuleNode[]; clarifications: { id: string; question: string; options: { id: string; label: string; description: string; nodes: RuleNode[]; problems: string[] }[] }[];
  unsupported: string[]; warnings: { label: string | null; message: string }[]; requires_confirmation: boolean; notice: string;
}
export interface SeriesPoint { period: string; value: number | null; reason: string | null }
