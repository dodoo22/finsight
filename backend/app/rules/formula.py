"""Safe, whitelisted formula language for custom indicators.

Grammar (a strict subset of Python expression syntax, checked node-by-node):

    expr     := number | metric_key | expr (+|-|*|/) expr | -expr | (expr) | call
    call     := abs(expr) | min(expr, expr, ...) | max(expr, expr, ...) | lag(expr, k)

* ``metric_key`` must be a registered indicator (``roe``, ``net_income`` ...).
* ``lag(expr, k)`` evaluates ``expr`` k periods earlier (k is an integer literal 1..12).
* The text is parsed with :func:`ast.parse` (``mode="eval"``) — which never executes code — and
  then *walked by our own evaluator*; any node type outside the whitelist is rejected. There is no
  ``eval``/``exec``, no attribute access, no subscripts, no strings, no comprehensions.
* Division by zero or any missing input yields a missing value with a reason, never an exception
  leaking to the user.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from app.indicators.registry import METRICS, MissingValue

MAX_LEN = 240
MAX_NODES = 80
MAX_DEPTH = 12
FUNCS = {"abs", "min", "max", "lag"}


class FormulaError(ValueError):
    pass


@dataclass
class Formula:
    expression: str
    tree: ast.Expression
    metrics: set[str] = field(default_factory=set)
    max_lag: int = 0


def _depth(node: ast.AST) -> int:
    kids = list(ast.iter_child_nodes(node))
    return 1 + (max(_depth(k) for k in kids) if kids else 0)


def compile_formula(expression: str, frequency: str = "annual") -> Formula:
    if not isinstance(expression, str) or not expression.strip():
        raise FormulaError("公式不可為空白")
    if len(expression) > MAX_LEN:
        raise FormulaError(f"公式長度不可超過 {MAX_LEN} 字元")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as e:
        raise FormulaError(f"公式語法錯誤：{e.msg}") from None

    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_NODES:
        raise FormulaError("公式過於複雜")
    if _depth(tree) > MAX_DEPTH:
        raise FormulaError("公式巢狀層數過深")

    f = Formula(expression=expression.strip(), tree=tree)

    def check(node: ast.AST, lag_acc: int = 0) -> None:
        if isinstance(node, ast.Expression):
            check(node.body, lag_acc)
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise FormulaError("公式只允許數字常數")
        elif isinstance(node, ast.Name):
            m = METRICS.get(node.id)
            if m is None:
                raise FormulaError(f"未知的指標代碼：{node.id}")
            if frequency not in m.frequencies:
                raise FormulaError(f"指標 {node.id} 不支援{'季度' if frequency == 'quarterly' else '年度'}資料")
            f.metrics.add(node.id)
            f.max_lag = max(f.max_lag, lag_acc)
        elif isinstance(node, ast.BinOp):
            if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
                raise FormulaError("只允許 + − × ÷ 運算")
            check(node.left, lag_acc)
            check(node.right, lag_acc)
        elif isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.USub, ast.UAdd)):
                raise FormulaError("不允許的一元運算")
            check(node.operand, lag_acc)
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS:
                raise FormulaError("只允許函數 abs、min、max、lag")
            if node.keywords:
                raise FormulaError("函數不接受具名參數")
            name = node.func.id
            if name == "abs" and len(node.args) != 1:
                raise FormulaError("abs() 需要 1 個參數")
            if name in ("min", "max") and len(node.args) < 2:
                raise FormulaError(f"{name}() 至少需要 2 個參數")
            if name == "lag":
                if len(node.args) != 2:
                    raise FormulaError("lag(運算式, 期數) 需要 2 個參數")
                k = node.args[1]
                if not (isinstance(k, ast.Constant) and isinstance(k.value, int) and not isinstance(k.value, bool)
                        and 1 <= k.value <= 12):
                    raise FormulaError("lag 的期數必須是 1–12 的整數")
                check(node.args[0], lag_acc + k.value)
                return
            for a in node.args:
                check(a, lag_acc)
        else:
            raise FormulaError(f"公式包含不允許的語法：{type(node).__name__}")

    check(tree)
    if not f.metrics:
        raise FormulaError("公式至少需要引用一個指標")
    return f


def evaluate_formula(f: Formula, lookup, idx: int) -> tuple[float, dict[str, float]]:
    """Evaluate at period index ``idx``. ``lookup(metric, idx) -> MetricPoint``.

    Returns (value, inputs). Raises MissingValue when any input is missing or a division by zero occurs.
    """
    inputs: dict[str, float] = {}

    def ev(node: ast.AST, i: int) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body, i)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            p = lookup(node.id, i)
            if p.value is None:
                raise MissingValue(f"{METRICS[node.id].name}：{p.reason or '無資料'}", p.code or "missing_input")
            inputs[node.id if i == idx else f"{node.id}@lag{idx - i}"] = p.value
            return p.value
        if isinstance(node, ast.UnaryOp):
            v = ev(node.operand, i)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp):
            a = ev(node.left, i)
            b = ev(node.right, i)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if b == 0:
                raise MissingValue("公式中除數為 0", "invalid_denominator")
            return a / b
        if isinstance(node, ast.Call):
            name = node.func.id  # type: ignore[attr-defined]
            if name == "lag":
                return ev(node.args[0], i - node.args[1].value)  # type: ignore[attr-defined]
            vals = [ev(a, i) for a in node.args]
            if name == "abs":
                return abs(vals[0])
            if name == "min":
                return min(vals)
            return max(vals)
        raise MissingValue("公式無法計算", "invalid_formula")  # pragma: no cover - guarded by compile

    if idx < 0:
        raise MissingValue("歷史資料期間不足", "insufficient_history")
    value = ev(f.tree, idx)
    return value, inputs
