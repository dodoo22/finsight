import pytest

from app.indicators.dataset import MetricPoint
from app.indicators.registry import MissingValue
from app.rules.formula import FormulaError, compile_formula, evaluate_formula

VALUES = {0: {"revenue": 100.0, "net_income": 10.0, "capex": 0.0},
          1: {"revenue": 120.0, "net_income": 12.0, "capex": 5.0}}


def lookup(metric, idx):
    v = VALUES.get(idx, {}).get(metric)
    return MetricPoint(v, None if v is not None else "無資料", None if v is not None else "missing_input")


def test_basic_arithmetic():
    f = compile_formula("net_income / revenue * 100")
    assert evaluate_formula(f, lookup, 1)[0] == pytest.approx(10.0)
    assert f.metrics == {"net_income", "revenue"}


def test_functions_and_lag():
    f = compile_formula("(revenue - lag(revenue, 1)) / lag(revenue, 1) * 100")
    assert evaluate_formula(f, lookup, 1)[0] == pytest.approx(20.0)
    assert f.max_lag == 1
    assert evaluate_formula(compile_formula("max(revenue, 500) + abs(-net_income)"), lookup, 1)[0] == 512
    with pytest.raises(MissingValue):
        evaluate_formula(f, lookup, 0)  # lag before first period


def test_division_by_zero_is_missing_not_crash():
    with pytest.raises(MissingValue) as e:
        evaluate_formula(compile_formula("revenue / capex"), lookup, 0)
    assert e.value.code == "invalid_denominator"


@pytest.mark.parametrize("expr", [
    "__import__('os').system('ls')",
    "revenue.__class__",
    "().__class__.__bases__",
    "[x for x in range(10)]",
    "revenue if net_income else 0",
    "open('/etc/passwd')",
    "eval('1')",
    "revenue ** 2",
    "revenue > 1",
    "'abc'",
    "lambda: 1",
    "revenue[0]",
    "lag(revenue, net_income)",
    "lag(revenue, 99)",
    "unknown_metric + 1",
    "1 + 2",
    "",
    "x" * 300,
])
def test_rejects_unsafe_or_invalid(expr):
    with pytest.raises(FormulaError):
        compile_formula(expr)


def test_frequency_support_checked():
    with pytest.raises(FormulaError):
        compile_formula("dividend_yield * 2", frequency="quarterly")
