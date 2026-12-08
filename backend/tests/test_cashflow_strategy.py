"""Count conditions and the corrected 14-condition cash-flow strategy (tests/data/cashflow_strategy_v3.json).

A = operating_cash_flow, B = investing_cash_flow, C = financing_cash_flow, D = cash dividend per share × shares,
E = cash. Hand-made data only (no network, no database).
"""

import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from app.lab import market, pit
from app.lab.selection import SelectionRule, completeness_report, score_strategy, select
from app.rules.engine import RuleEngine
from app.rules.schema import StrategyDefinition
from app.rules.validator import validate_definition
from tests.helpers import make_dataset, strategy

YEARS = [2019, 2020, 2021, 2022, 2023]
V3 = json.loads((Path(__file__).parent / "data" / "cashflow_strategy_v3.json").read_text(encoding="utf-8"))
PAIRS = [(f"c{i}f", f"c{i}p") for i in range(1, 8)]


@pytest.fixture(autouse=True)
def no_market(monkeypatch):
    monkeypatch.setattr(market, "prices", lambda code: ())
    monkeypatch.setattr(market, "dividends", lambda code: None)


def _years(**series):
    """series: field -> list of 5 values (2019..2023)."""
    return {y: {k: v[i] for k, v in series.items()} for i, y in enumerate(YEARS)}


def _engine(spec, d=V3):
    ds = make_dataset({c: {"annual": s} for c, s in spec.items()}, YEARS)
    return RuleEngine(ds, StrategyDefinition.model_validate(d))


def _leaf(eng, cid, code="X"):
    return eng.evaluate_leaf(next(c for c in eng.conditions if c.id == cid), code)


def _formula(expr):
    return {"type": "formula", "expression": expr, "unit": "twd_k"}


def _count(cid, expr, op, value, periods, requirement="all", min_count=None, applicable=None):
    c = {"kind": "count", "id": cid, "type": "soft", "left": _formula(expr), "operator": op, "value": value,
         "periods": periods, "requirement": requirement, "min_count": min_count}
    if applicable:
        c["applicable_when"] = applicable
    return c


# ------------------------------------------------------------------ count semantics
def test_item4_not_applicable_years_are_not_scored_and_none_applicable_is_unevaluable():
    # B(t-1) for t=2020..2023: 2019 -5 (applies), 2020 +5 (n/a), 2021 -5 (applies), 2022 +5 (n/a)
    spec = {"X": _years(operating_cash_flow=[10, 12, 11, 9, 8], investing_cash_flow=[-5, 5, -5, 5, -5]),
            "N": _years(operating_cash_flow=[10, 5, 4, 3, 2], investing_cash_flow=[1, 1, 1, 1, -5])}
    eng = _engine(spec)
    f, p = _leaf(eng, "c4f"), _leaf(eng, "c4p")
    years = {y["period"]: y["status"] for y in f.detail["years"]}
    assert years == {"2020": "pass", "2021": "na", "2022": "fail", "2023": "na"}
    assert (f.detail["applicable"], f.detail["hits"], f.detail["not_applicable"]) == (2, 1, 2)
    assert f.status == "fail"  # not every applicable year increased
    assert p.status == "fail"  # majority of 2 applicable years = 2; the n/a years never count as passes
    # A fell every year, but B(t-1) >= 0 in all four years -> nothing applicable -> unevaluable (missing, not 0)
    for cid in ("c4f", "c4p"):
        leaf = _leaf(eng, cid, "N")
        assert leaf.status == "missing" and leaf.left.reason_code == "not_applicable"
        assert "無法評估" in leaf.left.reason


def test_item4_majority_counts_hits_directly():
    # applicable every year (B always < 0); A up in 3 of 4 years -> strict fails, majority (3 >= 4//2+1) passes
    eng = _engine({"X": _years(operating_cash_flow=[10, 12, 14, 13, 15], investing_cash_flow=[-1] * 5)})
    assert _leaf(eng, "c4f").status == "fail" and _leaf(eng, "c4p").status == "pass"
    # 2 of 4: not a majority (the old median rule averaged the two middle values instead of counting)
    eng = _engine({"X": _years(operating_cash_flow=[10, 30, 20, 21, 1], investing_cash_flow=[-1] * 5)})
    assert _leaf(eng, "c4p").detail["hits"] == 2 and _leaf(eng, "c4p").status == "fail"


def test_count_missing_years_are_three_valued():
    d = strategy(_count("k", "cash - 0.9 * lag(cash, 1)", ">=", 0, 4, "at_least", 3))
    # 2020..2023 changes; cash 2021 missing -> changes 2021 and 2022 unknown
    eng = _engine({"X": _years(cash=[100, 100, None, 100, 100]), "Y": _years(cash=[100, 50, None, 50, 10]),
                   "Z": _years(cash=[100, 100, None, 100, 50])}, d)
    assert _leaf(eng, "k", "X").status == "missing"  # 1 known pass + 2 unknown (+1 known pass) → could be 2..4
    assert _leaf(eng, "k", "Y").status == "fail"     # 2 known fails out of 4 → at most 2 passes
    assert _leaf(eng, "k", "Z").status == "missing"  # 1 pass, 1 fail, 2 unknown → 1..3 passes: undecided
    eng = _engine({"X": _years(cash=[100, 100, 100, 100, None])}, d)
    assert _leaf(eng, "k").status == "pass"          # 3 known passes already satisfy 'at least 3'


def test_item5_warning_requires_outflow_and_inflow_and_handles_non_positive_a():
    w = "min(-investing_cash_flow - 1.0 * max(operating_cash_flow, 0), financing_cash_flow - 0.3 * max(operating_cash_flow, 0))"
    d = strategy(_count("w", w, ">", 0, 1, "at_least", 1))  # pass == the latest year is a warning year
    cases = [  # (A, B, C, warning?)
        (-100, 50, -10, False),   # A<0, B inflow: the old formula (−B − A = 50 > 0, C − 0.3A = 20 > 0) flagged this
        (-100, 50, 40, False),    # B >= 0 → never a warning
        (-100, -50, 0, False),    # C = 0 → not an inflow
        (-100, -50, 10, True),    # A <= 0: any outflow funded by an inflow is a warning
        (0, -1, 1, True),
        (100, -150, 40, True),    # outflow > 100% A and inflow > 30% A
        (100, -150, 20, False),   # inflow only 20% of A
        (100, -90, 40, False),    # outflow below A
    ]
    for a, b, c, warn in cases:
        eng = _engine({"X": _years(operating_cash_flow=[a] * 5, investing_cash_flow=[b] * 5, financing_cash_flow=[c] * 5)}, d)
        assert (_leaf(eng, "w").status == "pass") == warn, (a, b, c)


def test_item5_and_item7_strict_and_loose_counts():
    a, b, c = [100] * 5, [-150, -150, -10, -10, -10], [40] * 5  # warnings in 2019 and 2020 only
    eng = _engine({"X": _years(operating_cash_flow=a, investing_cash_flow=b, financing_cash_flow=c,
                               cash=[100, 95, 80, 79, 50])})
    assert _leaf(eng, "c5f").status == "fail" and _leaf(eng, "c5p").status == "pass"  # 3 of 5 without a warning
    # cash changes: 95≥90 ✓, 80<85.5 ✗, 79≥72 ✓, 50<71.1 ✗ → 2 of 4: strict and loose (≥3) both fail
    assert _leaf(eng, "c7f").detail["hits"] == 2
    assert _leaf(eng, "c7f").status == "fail" and _leaf(eng, "c7p").status == "fail"
    eng = _engine({"X": _years(cash=[100, 95, 80, 79, 75])})
    assert _leaf(eng, "c7f").status == "fail" and _leaf(eng, "c7p").status == "pass"  # 3 of 4


def test_item6_dividend_proxy_is_in_thousand_ntd():
    # 2 元/股 × 1,000 千股 = 2,000 千元; A = 2,500 千元 → A − D = 500 > 0
    eng = _engine({"X": _years(operating_cash_flow=[2500] * 5, cash_dividend_per_share=[2] * 5,
                               shares_outstanding=[1000] * 5)})
    leaf = _leaf(eng, "c6f")
    assert leaf.status == "pass" and leaf.left.value == pytest.approx(500)
    # a year without dividend data is missing — never treated as a zero dividend
    eng = _engine({"X": _years(operating_cash_flow=[2500] * 5, cash_dividend_per_share=[2, 2, 2, 2, None],
                               shares_outstanding=[1000] * 5)})
    assert _leaf(eng, "c6f").status == "missing"


# ------------------------------------------------------------------ item 5: strict ⇒ loose for every group
def test_strict_implies_loose_on_random_data_with_gaps():
    rng = np.random.default_rng(7)
    fields = ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "cash",
              "cash_dividend_per_share", "shares_outstanding"]
    spec = {}
    for k in range(400):
        s = {}
        for f in fields:
            drift = rng.normal(0, 40)  # trending series so "every year up" etc. actually occur
            v = rng.normal(0, 100) + drift * np.arange(5) + rng.normal(0, 15, 5)
            if not f.endswith("flow"):
                v = np.abs(v) + 1
            if f == "cash_dividend_per_share":
                v = v / 100  # 元/股 × 千股 must stay on the scale of A
            s[f] = [None if rng.random() < 0.06 else float(x) for x in v]
        spec[f"R{k}"] = _years(**s)
    eng = _engine(spec)
    seen = {f: 0 for f, _ in PAIRS}
    for code in spec:
        for f, p in PAIRS:
            if _leaf(eng, f, code).status == "pass":
                seen[f] += 1
                assert _leaf(eng, p, code).status == "pass", (code, f)
    assert all(n > 0 for n in seen.values()), str(seen)  # every strict condition was actually exercised


def test_v3_definition_shape():
    d = StrategyDefinition.model_validate(V3)
    eng = RuleEngine(make_dataset({}, YEARS), d)
    assert len(eng.conditions) == 14 and all(c.type == "soft" and c.weight == 1 for c in eng.conditions)
    assert d.scoring.soft_mode == "binary"
    assert validate_definition(d).valid
    text = json.dumps(V3, ensure_ascii=False)
    assert "FY2021" not in text and "FY2022" not in text and "中位數 ≥ 0" not in text


# ------------------------------------------------------------------ item 7: windows follow the selection date
def test_windows_are_relative_to_selection_date_and_never_read_ahead():
    base = _years(operating_cash_flow=[10, 11, 12, 13, 14], investing_cash_flow=[-1] * 5, cash=[100] * 5)
    ds = make_dataset({"X": {"annual": base}}, YEARS)
    d = StrategyDefinition.model_validate(V3)
    early = pit.build_pit(ds, date(2023, 3, 30))  # FY2022 report not yet due
    eng = RuleEngine(early, d)
    assert [y["period"] for y in _leaf(eng, "c4f").detail["years"]][-1] == "2021"
    later = RuleEngine(pit.build_pit(ds, date(2024, 4, 1)), d)
    assert [y["period"] for y in _leaf(later, "c4f").detail["years"]] == ["2020", "2021", "2022", "2023"]
    # changing FY2022/2023 must not change anything seen before 2023-03-31
    bad = {**base, 2022: {**base[2022], "operating_cash_flow": -999, "cash": 1},
           2023: {**base[2023], "operating_cash_flow": -999, "cash": 1}}
    ds2 = make_dataset({"X": {"annual": bad}}, YEARS)
    eng2 = RuleEngine(pit.build_pit(ds2, date(2023, 3, 30)), d)
    for c in eng.conditions:
        assert eng.evaluate_leaf(c, "X").public() == eng2.evaluate_leaf(c, "X").public(), c.id


# ------------------------------------------------------------------ item 6: complete-only selection
def test_require_complete_excludes_unevaluable_companies_and_reports_why():
    full = _years(operating_cash_flow=[10, 11, 12, 13, 14], investing_cash_flow=[-1] * 5, financing_cash_flow=[0] * 5,
                  cash=[100] * 5, cash_dividend_per_share=[1] * 5, shares_outstanding=[1] * 5)
    gap = {**full, 2023: {**full[2023], "cash_dividend_per_share": None}}
    ds = make_dataset({"OK": {"annual": full}, "GAP": {"annual": gap}}, YEARS)
    d = StrategyDefinition.model_validate(V3)
    rows = score_strategy(ds, d)
    by = {r["code"]: r for r in rows}
    assert by["GAP"]["missing"] == 2 and by["GAP"]["score"] is not None  # missing is excluded, not scored as 0
    assert {r["code"] for r in select(rows, SelectionRule("pass"))} == {"OK", "GAP"}
    assert [r["code"] for r in select(rows, SelectionRule("pass", require_complete=True))] == ["OK"]
    rep = completeness_report(rows, SelectionRule("pass", require_complete=True))
    assert (rep["universe"], rep["complete"], rep["excluded"]) == (2, 1, 1)
    assert {e["id"] for e in rep["by_condition"]} == {"c6f", "c6p"}
    assert rep["companies"][0]["code"] == "GAP" and "每股現金股利" in rep["companies"][0]["missing"][0]["reason"]
    assert "僅納入所有條件皆可評估" in SelectionRule("pass", require_complete=True).describe()


def test_validator_rejects_bad_count_settings():
    bad = strategy(_count("k", "cash", ">", 0, 3, "at_least", None))
    assert not validate_definition(bad).valid
    bad = strategy(_count("k", "cash", ">", 0, 3, "at_least", 4))
    assert not validate_definition(bad).valid
    ok = strategy(_count("k", "cash", ">", 0, 3, "majority"))
    assert validate_definition(ok).valid
