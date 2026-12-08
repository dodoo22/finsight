"""Rule validator: structural (Pydantic) + semantic checks.

Returns errors (block execution) and warnings (shown to the user, execution allowed). Every message
carries a JSON-path-like ``path`` and the condition id so the editor can highlight the field.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from pydantic import ValidationError

from app.indicators.registry import METRICS
from app.rules.formula import FormulaError, compile_formula
from app.rules.schema import (
    BenchmarkOperand,
    CompareCondition,
    ConstantOperand,
    CountCondition,
    FormulaOperand,
    Group,
    MetricOperand,
    StrategyDefinition,
    TrendCondition,
)

MAX_DEPTH = 5
MAX_CONDITIONS = 40
WINDOW_TRANSFORMS = {"mean", "median", "min", "max", "stdev", "cagr", "change", "pct_change"}


@dataclass
class Issue:
    level: str  # error | warning
    path: str
    message: str
    condition_id: str | None = None


@dataclass
class ValidationResult:
    valid: bool
    errors: list[Issue]
    warnings: list[Issue]
    definition: StrategyDefinition | None

    def public(self) -> dict:
        return {
            "valid": self.valid,
            "errors": [asdict(e) for e in self.errors],
            "warnings": [asdict(w) for w in self.warnings],
        }


def _operand_unit(op) -> str | None:
    if isinstance(op, MetricOperand):
        m = METRICS.get(op.metric)
        if m is None:
            return None
        if op.transform in ("cagr", "pct_change"):
            return "percent"
        return m.unit
    if isinstance(op, FormulaOperand):
        return op.unit
    return None


def _check_operand(op, path: str, cid: str, errors: list[Issue], warnings: list[Issue], available: dict[str, int]):
    if isinstance(op, MetricOperand):
        m = METRICS.get(op.metric)
        if m is None:
            errors.append(Issue("error", f"{path}.metric", f"未知的指標代碼「{op.metric}」", cid))
            return
        if op.frequency not in m.frequencies:
            errors.append(Issue("error", f"{path}.frequency",
                                f"「{m.name}」不提供{'季度' if op.frequency == 'quarterly' else '年度'}資料", cid))
    elif isinstance(op, FormulaOperand):
        try:
            f = compile_formula(op.expression, op.frequency)
        except FormulaError as e:
            errors.append(Issue("error", f"{path}.expression", str(e), cid))
            return
        if f.max_lag + op.offset >= available.get(op.frequency, 99):
            warnings.append(Issue("warning", f"{path}.expression", "公式引用的歷史期間超過資料庫可用範圍，將出現資料不足", cid))
    else:
        return

    if op.transform in WINDOW_TRANSFORMS:
        if not op.periods:
            errors.append(Issue("error", f"{path}.periods", f"使用「{op.transform}」時必須指定期數 periods", cid))
        elif op.transform in ("cagr", "change", "pct_change") and op.periods < 1:
            errors.append(Issue("error", f"{path}.periods", "期數至少為 1", cid))
        elif op.transform == "stdev" and op.periods < 2:
            errors.append(Issue("error", f"{path}.periods", "標準差至少需要 2 期", cid))
        else:
            need = op.periods + (1 if op.transform in ("cagr", "change", "pct_change") else 0) + op.offset
            avail = available.get(op.frequency, 99)
            if need > avail:
                warnings.append(Issue("warning", f"{path}.periods",
                                      f"需要 {need} 期資料，但資料庫僅有 {avail} 期，所有公司都將資料不足", cid))
    elif op.periods not in (None, 1) and op.transform == "value":
        warnings.append(Issue("warning", f"{path}.periods", "transform=value 時不使用 periods", cid))


def validate_definition(raw: dict | StrategyDefinition, available_periods: dict[str, int] | None = None,
                        industries: list[str] | None = None) -> ValidationResult:
    errors: list[Issue] = []
    warnings: list[Issue] = []
    available = available_periods or {}

    if isinstance(raw, StrategyDefinition):
        d = raw
    else:
        try:
            d = StrategyDefinition.model_validate(raw)
        except ValidationError as e:
            for err in e.errors()[:20]:
                loc = ".".join(str(x) for x in err["loc"])
                errors.append(Issue("error", loc, f"格式錯誤：{err['msg']}"))
            return ValidationResult(False, errors, warnings, None)

    ids: set[str] = set()
    n_cond = 0
    n_hard = 0
    n_soft = 0

    def walk(node, path: str, depth: int):
        nonlocal n_cond, n_hard, n_soft
        if node.id in ids:
            errors.append(Issue("error", f"{path}.id", f"ID「{node.id}」重複", node.id))
        ids.add(node.id)
        if isinstance(node, Group):
            if depth > MAX_DEPTH:
                errors.append(Issue("error", path, f"巢狀群組最多 {MAX_DEPTH} 層", node.id))
            if not node.children and depth > 0:
                warnings.append(Issue("warning", path, "空的條件群組將被忽略", node.id))
            for i, ch in enumerate(node.children):
                walk(ch, f"{path}.children[{i}]", depth + 1)
            return

        n_cond += 1
        cid = node.id
        if node.type == "hard":
            n_hard += 1
        else:
            n_soft += 1
            if node.weight <= 0:
                errors.append(Issue("error", f"{path}.weight", "軟性條件的權重必須大於 0", cid))
        _check_operand(node.left, f"{path}.left", cid, errors, warnings, available)

        if isinstance(node, CompareCondition):
            r = node.right
            if isinstance(r, (MetricOperand, FormulaOperand)):
                _check_operand(r, f"{path}.right", cid, errors, warnings, available)
                lu, ru = _operand_unit(node.left), _operand_unit(r)
                if lu and ru and lu != ru and "none" not in (lu, ru):
                    warnings.append(Issue("warning", f"{path}.right", f"左右兩側單位不同（{lu} vs {ru}）", cid))
            if isinstance(r, BenchmarkOperand):
                if r.benchmark.endswith("percentile") and r.percentile is None:
                    errors.append(Issue("error", f"{path}.right.percentile", "百分位數基準必須指定 percentile", cid))
                if r.benchmark.startswith("self_history"):
                    if not r.periods:
                        errors.append(Issue("error", f"{path}.right.periods", "自身歷史基準必須指定比較期數", cid))
                    elif r.periods < 2 and r.benchmark in ("self_history_mean", "self_history_median"):
                        warnings.append(Issue("warning", f"{path}.right.periods", "歷史基準期數過少，代表性有限", cid))
            if node.operator == "between":
                if not isinstance(r, ConstantOperand) or node.upper is None:
                    errors.append(Issue("error", f"{path}.upper", "between 需要常數下限（right）與上限（upper）", cid))
                elif node.upper <= r.value:
                    errors.append(Issue("error", f"{path}.upper", "上限必須大於下限", cid))
            if node.operator in ("==", "!=") and isinstance(r, ConstantOperand):
                warnings.append(Issue("warning", f"{path}.operator", "財務數值為連續值，「等於」比較幾乎不會成立", cid))
            # unit sanity: percent metric compared with a fraction-looking constant
            if isinstance(r, ConstantOperand) and _operand_unit(node.left) == "percent" and 0 < abs(r.value) < 1 \
                    and node.operator in (">", ">=", "<", "<="):
                warnings.append(Issue("warning", f"{path}.right.value",
                                      f"百分比指標以百分點表示：{r.value} 代表 {r.value}%，若想表示 {r.value * 100:g}% 請輸入 {r.value * 100:g}",
                                      cid))
        elif isinstance(node, CountCondition):
            if node.left.transform != "value":
                errors.append(Issue("error", f"{path}.left.transform", "計次條件逐期判定，指標不可再加轉換", cid))
            app = node.applicable_when
            if app is not None:
                _check_operand(app.left, f"{path}.applicable_when.left", cid, errors, warnings, available)
                if app.left.transform != "value":
                    errors.append(Issue("error", f"{path}.applicable_when.left.transform", "適用條件逐期判定，不可再加轉換", cid))
                if app.left.frequency != node.left.frequency:
                    errors.append(Issue("error", f"{path}.applicable_when.left.frequency", "適用條件與判定指標的頻率必須相同", cid))
            if node.requirement == "at_least":
                if node.min_count is None:
                    errors.append(Issue("error", f"{path}.min_count", "「至少 K 期符合」必須指定 min_count", cid))
                elif node.min_count > node.periods:
                    errors.append(Issue("error", f"{path}.min_count", "至少符合期數不可大於檢查期數", cid))
                if app is not None:
                    warnings.append(Issue("warning", f"{path}.requirement",
                                          "有適用條件時，「至少 K 期」以符合次數計，不適用年度不會補足次數；建議改用全部或過半數", cid))
            if node.min_applicable > node.periods:
                errors.append(Issue("error", f"{path}.min_applicable", "最少適用期數不可大於檢查期數", cid))
            need = node.periods + node.left.offset
            avail = available.get(node.left.frequency, 99)
            if need > avail:
                warnings.append(Issue("warning", f"{path}.periods",
                                      f"需要 {need} 期資料，但資料庫僅有 {avail} 期，所有公司都將資料不足", cid))
        elif isinstance(node, TrendCondition):
            if node.left.transform != "value":
                errors.append(Issue("error", f"{path}.left.transform", "趨勢條件的指標不可再加轉換", cid))
            if node.min_count is not None and node.min_count > node.periods:
                errors.append(Issue("error", f"{path}.min_count", "至少符合次數不可大於檢查期數", cid))
            lag = 4 if (node.left.frequency == "quarterly" and node.basis == "yoy") else 1
            need = node.periods * lag + 1 + node.left.offset
            avail = available.get(node.left.frequency, 99)
            if need > avail:
                warnings.append(Issue("warning", f"{path}.periods",
                                      f"需要 {need} 期資料，但資料庫僅有 {avail} 期，所有公司都將資料不足", cid))

    walk(d.root, "root", 0)

    if n_cond == 0:
        errors.append(Issue("error", "root", "策略至少需要一個條件"))
    if n_cond > MAX_CONDITIONS:
        errors.append(Issue("error", "root", f"條件數量不可超過 {MAX_CONDITIONS}"))
    if n_cond > 0 and n_hard == 0:
        warnings.append(Issue("warning", "root", "沒有硬性條件：所有公司都會進入評分，僅以軟性條件排序"))
    if industries is not None:
        for ind in d.universe.industries:
            if ind not in industries:
                errors.append(Issue("error", "universe.industries", f"未知的產業「{ind}」"))

    return ValidationResult(not errors, errors, warnings, d if not errors else d)
