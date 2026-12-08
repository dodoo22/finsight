"""Strategy rule schema (version 1.0).

A strategy is a tree:

    StrategyDefinition
      └─ root: Group(logic=AND|OR, negate)
            ├─ Group ...                       (nested, max depth 5)
            ├─ CompareCondition  left <op> right
            ├─ TrendCondition    metric increases/decreases over N periods
            └─ CountCondition    count the periods (of the latest N) whose value passes a per-period test,
                                 optionally only over "applicable" periods

Operands
    metric    — a registered indicator (see indicators/registry.py), optionally transformed over a
                window: value | mean | median | min | max | stdev | cagr | change | pct_change
    formula   — a whitelisted arithmetic expression over indicator keys (parsed safely, never eval'd)
    constant  — a number, in the unit of the left-hand metric (percent metrics: 15 means 15 %)
    benchmark — industry / market statistics or the company's own history of the *left* operand

Hard conditions decide eligibility; soft conditions only contribute to the weighted score and are
ignored by the AND/OR/NOT logic. The full JSON Schema is served at GET /api/meta/rule-schema.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.1"  # 1.1: CountCondition (kind="count")

Frequency = Literal["annual", "quarterly"]
Transform = Literal["value", "mean", "median", "min", "max", "stdev", "cagr", "change", "pct_change"]
Operator = Literal[">", ">=", "<", "<=", "==", "!=", "between"]
BenchmarkKind = Literal[
    "industry_mean", "industry_median", "industry_percentile",
    "market_mean", "market_median", "market_percentile",
    "self_history_mean", "self_history_median", "self_history_min", "self_history_max",
]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MetricOperand(_Base):
    type: Literal["metric"] = "metric"
    metric: str = Field(description="指標代碼，例如 roe、revenue、debt_ratio")
    frequency: Frequency = "annual"
    offset: int = Field(0, ge=0, le=12, description="0 = 最新一期，1 = 前一期 …")
    transform: Transform = "value"
    periods: int | None = Field(None, ge=1, le=10, description="視窗期數（年度＝年、季度＝季）")


class FormulaOperand(_Base):
    type: Literal["formula"] = "formula"
    expression: str = Field(max_length=240, description="例如 operating_cash_flow / net_income")
    unit: Literal["percent", "times", "twd_k", "twd", "none"] = "none"
    label: str | None = None
    frequency: Frequency = "annual"
    offset: int = Field(0, ge=0, le=12)
    transform: Transform = "value"
    periods: int | None = Field(None, ge=1, le=10)


class ConstantOperand(_Base):
    type: Literal["constant"] = "constant"
    value: float


class BenchmarkOperand(_Base):
    type: Literal["benchmark"] = "benchmark"
    benchmark: BenchmarkKind
    percentile: float | None = Field(None, ge=0, le=100)
    periods: int | None = Field(None, ge=1, le=10, description="自身歷史比較的期數（不含本期）")
    multiplier: float = Field(1.0, gt=0, le=10, description="基準 × 倍數，例如歷史中位數 × 1.2")


LeftOperand = Annotated[Union[MetricOperand, FormulaOperand], Field(discriminator="type")]
RightOperand = Annotated[Union[ConstantOperand, BenchmarkOperand, MetricOperand, FormulaOperand],
                         Field(discriminator="type")]


class _ConditionBase(_Base):
    id: str = Field(min_length=1, max_length=40)
    label: str | None = Field(None, max_length=120)
    type: Literal["hard", "soft"] = "hard"
    weight: float = Field(1.0, ge=0, le=100, description="軟性條件權重（硬性條件不使用）")
    missing_policy: Literal["unknown", "exclude"] = Field(
        "unknown", description="unknown：資料不足列為待確認；exclude：使用者明確要求資料不足即排除")
    note: str | None = Field(None, max_length=300)


class CompareCondition(_ConditionBase):
    kind: Literal["compare"] = "compare"
    left: LeftOperand
    operator: Operator
    right: RightOperand
    upper: float | None = Field(None, description="operator=between 時的上限（下限放在 right）")
    tolerance: float | None = Field(None, gt=0, description="軟性評分的容忍距離；未設定時採 |門檻| × 50%")


class TrendCondition(_ConditionBase):
    kind: Literal["trend"] = "trend"
    left: LeftOperand
    direction: Literal["increasing", "decreasing", "non_decreasing", "non_increasing"]
    periods: int = Field(ge=1, le=9, description="檢查最近 N 次變化（需 N+1 期資料）")
    min_count: int | None = Field(None, ge=1, description="至少幾次符合；未設定代表每一次都要符合")
    basis: Literal["sequential", "yoy"] = Field(
        "sequential", description="季資料：sequential=與上一季比較，yoy=與去年同季比較")


class CountApplicability(_Base):
    """A per-period rule deciding whether a period counts at all (e.g. 'the prior year had a net investment outflow')."""
    left: LeftOperand
    operator: Literal[">", ">=", "<", "<="]
    value: float = 0
    label: str | None = Field(None, max_length=120)


class CountCondition(_ConditionBase):
    """Per-period test counted over the latest N periods.

    For each of the latest ``periods`` periods: if ``applicable_when`` is set and false → not applicable
    (neither pass nor fail); otherwise the period passes when ``left <operator> value``.
    requirement: all — every applicable period passes; majority — more than half of the applicable periods
    (⌊n/2⌋+1); at_least — at least ``min_count`` passing periods. Fewer than ``min_applicable`` applicable
    periods → missing（無法評估）. Missing inputs are handled three-valued: the result is pass / fail only if
    it is the same for every possible value of the missing periods.
    """
    kind: Literal["count"] = "count"
    left: LeftOperand
    operator: Literal[">", ">=", "<", "<="]
    value: float = 0
    periods: int = Field(ge=1, le=10, description="檢查最近 N 期（每期各自判定）")
    requirement: Literal["all", "majority", "at_least"] = "all"
    min_count: int | None = Field(None, ge=1, le=10, description="requirement=at_least 時至少幾期符合")
    applicable_when: CountApplicability | None = Field(None, description="適用條件；不成立的期間標記為不適用，不計分")
    min_applicable: int = Field(1, ge=1, le=10, description="適用期數少於此值時列為無法評估")


class Group(_Base):
    kind: Literal["group"] = "group"
    id: str = Field(min_length=1, max_length=40)
    label: str | None = Field(None, max_length=120)
    logic: Literal["AND", "OR"] = "AND"
    negate: bool = Field(False, description="NOT：整組結果反轉")
    children: list["Node"] = Field(default_factory=list)


Node = Annotated[Union[Group, CompareCondition, TrendCondition, CountCondition], Field(discriminator="kind")]
Group.model_rebuild()


class ScoringConfig(_Base):
    soft_mode: Literal["linear", "binary"] = Field(
        "linear", description="linear：未達標時依差距給部分分數；binary：達標 1 分、未達標 0 分")
    default_tolerance_ratio: float = Field(0.5, gt=0, le=5)


class Universe(_Base):
    industries: list[str] = Field(default_factory=list, description="適用產業；空白 = 全部")
    markets: list[Literal["上市", "上櫃"]] = Field(default_factory=list)
    exclude_codes: list[str] = Field(default_factory=list)


class StrategyDefinition(_Base):
    schema_version: str = SCHEMA_VERSION
    root: Group
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    universe: Universe = Field(default_factory=Universe)


Condition = Union[CompareCondition, TrendCondition, CountCondition]


def iter_conditions(node: Group | Condition, depth: int = 0):
    """Yield (condition, depth, ancestors) for every leaf condition."""
    if isinstance(node, Group):
        for ch in node.children:
            yield from iter_conditions(ch, depth + 1)
    else:
        yield node, depth


def iter_nodes(node: Group | Condition, depth: int = 0):
    yield node, depth
    if isinstance(node, Group):
        for ch in node.children:
            yield from iter_nodes(ch, depth + 1)


def json_schema() -> dict:
    return StrategyDefinition.model_json_schema()
