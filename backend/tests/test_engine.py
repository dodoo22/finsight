"""Rule engine, screening/ranking and diagnostics on a hand-checkable dataset.

Industry X: A, B, C, D (debt ratios 30, 50, 40, 60 → median 45). Industry Y: E alone.
Revenue:  A 100,110,121,133.1 (+10%/yr) | B 100,90,95,120 | C flat 100 | D missing 2024 | E 100..400
"""

import copy

import pytest

from app.interaction.diagnostics import analyze
from app.rules.engine import RuleEngine
from app.rules.schema import StrategyDefinition
from app.screening.ranking import screen
from tests.helpers import cmp, make_dataset, strategy

YEARS = [2021, 2022, 2023, 2024]


def _rows(revs, debt, ni=None):
    out = {}
    for y, r in zip(YEARS, revs):
        out[y] = {"revenue": r, "total_assets": 100, "total_liabilities": debt, "equity": 100 - debt,
                  "net_income": None if r is None else (ni or 0.1) * r}
    return out


@pytest.fixture(scope="module")
def ds():
    return make_dataset({
        "A": {"industry": "X", "annual": _rows([100, 110, 121, 133.1], 30)},
        "B": {"industry": "X", "annual": _rows([100, 90, 95, 120], 50)},
        "C": {"industry": "X", "annual": _rows([100, 100, 100, 100], 40)},
        "D": {"industry": "X", "annual": _rows([100, 100, 100, None], 60)},
        "E": {"industry": "Y", "annual": _rows([100, 200, 300, 400], 20)},
    }, YEARS)


def run(ds, d):
    defn = StrategyDefinition.model_validate(d)
    eng = RuleEngine(ds, defn)
    return eng, {r["code"]: r for r in screen(ds, defn, eng)["results"]}


def leaf(res, cid):
    return next(c for c in res["conditions"] if c["id"] == cid)


def test_constant_compare(ds):
    _, r = run(ds, strategy(cmp("d", "debt_ratio", "<", 45)))
    assert {c for c, x in r.items() if x["classification"] == "full"} == {"A", "C", "E"}
    assert r["B"]["classification"] == "fail"


def test_industry_median_benchmark_and_insufficient_peers(ds):
    c = cmp("d", "debt_ratio", "<", 0)
    c["right"] = {"type": "benchmark", "benchmark": "industry_median"}
    _, r = run(ds, strategy(c))
    assert leaf(r["A"], "d")["right"]["value"] == pytest.approx(45)
    assert leaf(r["A"], "d")["right"]["benchmark"]["sample_size"] == 4
    assert r["A"]["classification"] == "full" and r["B"]["classification"] == "fail"
    # Industry Y has one company → benchmark missing → never "fail", reported as insufficient
    assert leaf(r["E"], "d")["status"] == "missing"
    assert r["E"]["classification"] == "insufficient"


def test_industry_percentile_and_multiplier(ds):
    c = cmp("d", "debt_ratio", "<=", 0)
    c["right"] = {"type": "benchmark", "benchmark": "industry_percentile", "percentile": 25, "multiplier": 1.1}
    _, r = run(ds, strategy(c))
    # numpy linear percentile of [30,40,50,60] at 25% = 37.5 → ×1.1 = 41.25
    assert leaf(r["A"], "d")["right"]["value"] == pytest.approx(41.25)
    assert leaf(r["C"], "d")["status"] == "pass"


def test_cagr_and_windows(ds):
    _, r = run(ds, strategy(cmp("g", "revenue", ">=", 9.99, transform="cagr", periods=3),
                            cmp("m", "revenue", ">", 0, transform="min", periods=4)))
    assert leaf(r["A"], "g")["left"]["value"] == pytest.approx(10.0)
    assert leaf(r["B"], "g")["left"]["value"] == pytest.approx(((120 / 100) ** (1 / 3) - 1) * 100, abs=1e-3)
    assert leaf(r["D"], "g")["status"] == "missing"
    assert leaf(r["D"], "m")["status"] == "missing"
    assert "2024" in leaf(r["D"], "m")["left"]["reason"]


def test_self_history_benchmark(ds):
    c = cmp("h", "revenue", ">=", 0)
    c["right"] = {"type": "benchmark", "benchmark": "self_history_mean", "periods": 3}
    _, r = run(ds, strategy(c))
    assert leaf(r["A"], "h")["right"]["value"] == pytest.approx((121 + 110 + 100) / 3)
    assert leaf(r["A"], "h")["status"] == "pass"
    assert leaf(r["C"], "h")["status"] == "pass"  # 100 >= 100


def test_trend_and_min_count(ds):
    t = {"kind": "trend", "id": "t", "left": {"type": "metric", "metric": "revenue"}, "direction": "increasing",
         "periods": 3}
    _, r = run(ds, strategy(t))
    assert r["A"]["classification"] == "full"
    assert leaf(r["B"], "t")["detail"]["hits"] == 2 and r["B"]["classification"] == "fail"
    assert r["D"]["classification"] == "insufficient"
    t2 = dict(t, min_count=2)
    _, r = run(ds, strategy(t2))
    assert r["B"]["classification"] == "full"


def test_formula_operand(ds):
    c = {"kind": "compare", "id": "f", "left": {"type": "formula", "expression": "net_income / revenue * 100",
                                                 "unit": "percent"},
         "operator": ">=", "right": {"type": "constant", "value": 10}}
    _, r = run(ds, strategy(c))
    assert leaf(r["A"], "f")["left"]["value"] == pytest.approx(10.0)
    assert r["D"]["classification"] == "insufficient"


def test_three_valued_logic(ds):
    fail_ = cmp("f", "debt_ratio", ">", 99)        # everybody fails
    pass_ = cmp("p", "debt_ratio", "<", 99)        # everybody passes
    miss_ = cmp("m", "revenue", ">", 0)            # D missing, others pass
    _, r = run(ds, strategy(fail_, miss_))
    assert r["D"]["hard_status"] == "fail"                         # AND(fail, missing) = fail
    _, r = run(ds, strategy(pass_, miss_))
    assert r["D"]["hard_status"] == "missing"                      # AND(pass, missing) = missing
    assert r["D"]["classification"] == "insufficient"
    _, r = run(ds, strategy(fail_, miss_, logic="OR"))
    assert r["D"]["hard_status"] == "missing"                      # OR(fail, missing) = missing
    _, r = run(ds, strategy(pass_, miss_, logic="OR"))
    assert r["D"]["hard_status"] == "pass"                         # OR(pass, missing) = pass
    neg = {"kind": "group", "id": "n", "logic": "AND", "negate": True, "children": [miss_]}
    _, r = run(ds, strategy(neg))
    assert r["D"]["hard_status"] == "missing"                      # NOT(missing) = missing
    assert r["A"]["hard_status"] == "fail"                         # NOT(pass) = fail


def test_negated_leaf_counts_as_satisfied(ds):
    dec = {"kind": "trend", "id": "dec", "left": {"type": "metric", "metric": "revenue"},
           "direction": "decreasing", "periods": 3}
    _, r = run(ds, strategy({"kind": "group", "id": "n", "negate": True, "children": [dec]}))
    a = leaf(r["A"], "dec")
    assert a["raw_status"] == "fail" and a["status"] == "pass" and a["negated"]
    assert r["A"]["classification"] == "full" and r["A"]["passed"] == 1 and r["A"]["failed"] == 0


def test_nested_groups(ds):
    # debt < 35 OR (revenue cagr >= 5 AND NOT debt > 55)
    inner = {"kind": "group", "id": "g2", "logic": "AND", "children": [
        cmp("cg", "revenue", ">=", 5, transform="cagr", periods=3),
        {"kind": "group", "id": "g3", "negate": True, "children": [cmp("hd", "debt_ratio", ">", 55)]}]}
    _, r = run(ds, strategy({"kind": "group", "id": "g1", "logic": "OR",
                             "children": [cmp("ld", "debt_ratio", "<", 35), inner]}))
    assert r["A"]["hard_status"] == "pass"   # low debt
    assert r["B"]["hard_status"] == "pass"   # cagr 6.27 and debt 50 not > 55
    assert r["C"]["hard_status"] == "fail"   # cagr 0
    # D: low-debt fails; inner AND = (cagr missing, NOT(debt 60 > 55) = fail) = fail → OR(fail, fail) = fail
    assert r["D"]["hard_status"] == "fail"


def test_soft_scoring_formula_and_missing_exclusion(ds):
    d = strategy(cmp("s1", "debt_ratio", "<=", 35, type_="soft", weight=3),
                 cmp("s2", "revenue_growth", ">=", 20, type_="soft", weight=1))
    _, r = run(ds, d)
    # B: debt 50 vs 35 → gap 15, tolerance = 35×0.5 = 17.5 → s=1−15/17.5; growth 26.3% passes
    s_debt = 1 - 15 / 17.5
    assert r["B"]["score"] == pytest.approx(100 * (3 * s_debt + 1) / 4, abs=0.01)
    assert r["B"]["classification"] == "partial"
    # D: growth missing → excluded from numerator and denominator; debt 60 → gap 25 > 17.5 → 0
    assert r["D"]["score"] == pytest.approx(0.0)
    assert r["D"]["score_coverage"] == pytest.approx(0.75)
    assert r["D"]["classification"] == "partial"   # no hard conditions → hard pass; soft missing ≠ full
    # binary mode
    d["scoring"] = {"soft_mode": "binary"}
    _, r = run(ds, d)
    assert r["B"]["score"] == pytest.approx(25.0)


def test_hard_only_score_is_pass_ratio(ds):
    _, r = run(ds, strategy(cmp("a", "debt_ratio", "<", 45), cmp("b", "revenue", ">", 105)))
    assert r["C"]["score"] == pytest.approx(50.0) and r["C"]["classification"] == "fail"


def test_missing_policy_exclude(ds):
    c = cmp("m", "revenue", ">", 0)
    c["missing_policy"] = "exclude"
    _, r = run(ds, strategy(c))
    assert r["D"]["classification"] == "fail"
    assert leaf(r["D"], "m")["missing_as_fail"]


def test_universe_filter(ds):
    _, r = run(ds, strategy(cmp("a", "debt_ratio", "<", 99), universe={"industries": ["Y"]}))
    assert set(r) == {"E"}


def test_ranking_order(ds):
    d = strategy(cmp("h", "debt_ratio", "<", 55), cmp("s", "revenue_growth", ">=", 20, type_="soft"))
    defn = StrategyDefinition.model_validate(d)
    out = screen(ds, defn)
    classes = [r["classification"] for r in out["results"]]
    order = {"full": 0, "partial": 1, "insufficient": 2, "fail": 3}
    assert classes == sorted(classes, key=order.get)
    assert out["counts"]["fail"] == 1  # D (debt 60)


def test_diagnostics_suggestions_are_data_driven_and_do_not_mutate(ds):
    d = strategy(cmp("g", "revenue_growth", ">=", 15), cmp("d", "debt_ratio", "<", 35))
    defn = StrategyDefinition.model_validate(d)
    before = copy.deepcopy(defn.model_dump())
    out = analyze(ds, defn)
    assert out["pass_count"] == 1  # only E
    sug = [s for s in out["suggestions"] if s["kind"] == "threshold" and s["condition_id"] == "g"]
    assert sug and sug[0]["to"] == pytest.approx(10.0)
    assert [a["code"] for a in sug[0]["added"]] == ["A"]
    assert sug[0]["after_count"] == 2
    loo = {x["id"]: x for x in out["leave_one_out"]}
    assert loo["d"]["count_without"] == 2 and loo["d"]["added"] == 1   # B joins without the debt rule
    indiv = {x["id"]: x for x in out["individual"]}
    assert indiv["g"]["pass"] == 2 and indiv["g"]["missing"] == 1
    assert defn.model_dump() == before


def test_conflict_detection(ds):
    d = strategy(cmp("hi", "debt_ratio", ">", 55), cmp("lo", "debt_ratio", "<", 25))
    out = analyze(ds, StrategyDefinition.model_validate(d))
    assert out["conflicts"] and set(out["conflicts"][0]["ids"]) == {"hi", "lo"}
