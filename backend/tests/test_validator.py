from app.rules.validator import validate_definition
from tests.helpers import cmp, strategy

AVAIL = {"annual": 7, "quarterly": 11}


def msgs(res):
    return [i.message for i in res.errors], [i.message for i in res.warnings]


def test_valid_preset_like_definition():
    res = validate_definition(strategy(cmp("a", "roe", ">=", 15)), AVAIL)
    assert res.valid, res.errors


def test_unknown_metric_and_duplicate_ids():
    res = validate_definition(strategy(cmp("a", "magic", ">=", 1), cmp("a", "roe", ">", 1)), AVAIL)
    errs, _ = msgs(res)
    assert not res.valid
    assert any("未知的指標" in e for e in errs)
    assert any("重複" in e for e in errs)


def test_window_transform_requires_periods():
    res = validate_definition(strategy(cmp("a", "revenue", ">=", 10, transform="cagr")), AVAIL)
    assert not res.valid and any("periods" in e for e in msgs(res)[0])


def test_history_longer_than_dataset_warns():
    res = validate_definition(strategy(cmp("a", "revenue", ">=", 10, transform="cagr", periods=8)), AVAIL)
    assert res.valid and any("資料不足" in w for w in msgs(res)[1])


def test_percent_unit_sanity_warning():
    res = validate_definition(strategy(cmp("a", "roe", ">=", 0.15)), AVAIL)
    assert res.valid and any("百分點" in w for w in msgs(res)[1])


def test_percentile_benchmark_needs_percentile():
    c = cmp("a", "roe", ">=", 0)
    c["right"] = {"type": "benchmark", "benchmark": "industry_percentile"}
    assert not validate_definition(strategy(c), AVAIL).valid


def test_self_history_needs_periods():
    c = cmp("a", "pe", "<=", 0)
    c["right"] = {"type": "benchmark", "benchmark": "self_history_median"}
    assert not validate_definition(strategy(c), AVAIL).valid


def test_between_bounds():
    c = cmp("a", "debt_ratio", "between", 50)
    c["upper"] = 40
    assert not validate_definition(strategy(c), AVAIL).valid
    c["upper"] = 60
    assert validate_definition(strategy(c), AVAIL).valid


def test_quarterly_only_annual_metric_rejected():
    res = validate_definition(strategy(cmp("a", "dividend_yield", ">=", 3, frequency="quarterly")), AVAIL)
    assert not res.valid


def test_bad_formula_rejected():
    c = {"kind": "compare", "id": "f", "left": {"type": "formula", "expression": "__import__('os')"},
         "operator": ">", "right": {"type": "constant", "value": 0}}
    assert not validate_definition(strategy(c), AVAIL).valid


def test_structural_errors_reported_not_raised():
    res = validate_definition({"root": {"kind": "group", "id": "root", "children": [{"kind": "nope"}]}}, AVAIL)
    assert not res.valid and res.errors


def test_empty_strategy_rejected_and_soft_only_warns():
    assert not validate_definition(strategy(), AVAIL).valid
    res = validate_definition(strategy(cmp("a", "roe", ">=", 10, type_="soft")), AVAIL)
    assert res.valid and any("沒有硬性條件" in w for w in msgs(res)[1])


def test_nesting_depth_limit():
    node = cmp("leaf", "roe", ">", 1)
    for i in range(7):
        node = {"kind": "group", "id": f"g{i}", "children": [node]}
    assert not validate_definition(strategy(node), AVAIL).valid


def test_trend_min_count_bound():
    t = {"kind": "trend", "id": "t", "left": {"type": "metric", "metric": "revenue"}, "direction": "increasing",
         "periods": 3, "min_count": 4}
    assert not validate_definition(strategy(t), AVAIL).valid
