"""The 「A–E 原始規則量化版」 definition (tests/data/cashflow_strategy_ae_original.json).

Same 7 groups / 14 equal-weight soft conditions as v3 (tests/data/cashflow_strategy_v3.json); only group 6 differs:
D is pre-tax income (A − D = operating_cash_flow − pretax_income), not the cash-dividend estimate.
Hand-made data only (no network, no database). These tests use the generic rule engine; nothing here is special-cased
in application code.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.lab import market, pit
from app.models import RAW_FIELDS
from app.rules.engine import RuleEngine
from app.rules.schema import StrategyDefinition
from app.rules.validator import validate_definition
from app.screening.ranking import evaluate_company
from tests.helpers import make_dataset

DATA = Path(__file__).parent / "data"
V3 = json.loads((DATA / "cashflow_strategy_v3.json").read_text(encoding="utf-8"))
ORIG = json.loads((DATA / "cashflow_strategy_ae_original.json").read_text(encoding="utf-8"))
YEARS = [2019, 2020, 2021, 2022, 2023]


@pytest.fixture(autouse=True)
def no_market(monkeypatch):
    monkeypatch.setattr(market, "prices", lambda code: ())
    monkeypatch.setattr(market, "dividends", lambda code: None)


def _engine(a, d, years=YEARS, as_of=None):
    """a, d: operating cash flow and pre-tax income per year (None = not reported)."""
    annual = {}
    for i, y in enumerate(years):
        row = {"investing_cash_flow": -1.0, "financing_cash_flow": 0.0, "cash": 100.0}
        if a[i] is not None:
            row["operating_cash_flow"] = a[i]
        if d[i] is not None:
            row["pretax_income"] = d[i]
        annual[y] = row
    ds = make_dataset({"X": {"annual": annual}}, years)
    if as_of:
        ds = pit.build_pit(ds, as_of)
    return RuleEngine(ds, StrategyDefinition.model_validate(ORIG))


def _c6(eng):
    out = {}
    for cid in ("c6f", "c6p"):
        out[cid] = eng.evaluate_leaf(next(c for c in eng.conditions if c.id == cid), "X").status
    return out["c6f"], out["c6p"]


def test_definition_is_valid_and_only_group_6_differs_from_v3():
    d = StrategyDefinition.model_validate(ORIG)
    assert validate_definition(d).valid
    eng = RuleEngine(make_dataset({}, YEARS), d)
    assert [c.id for c in eng.conditions] == [f"c{i}{k}" for i in range(1, 8) for k in "fp"]
    assert all(c.type == "soft" and c.weight == 1 and c.missing_policy == "unknown" for c in eng.conditions)
    assert d.scoring.soft_mode == "binary" and ORIG["schema_version"] == V3["schema_version"]
    assert {k: v for k, v in ORIG.items() if k != "root"} == {k: v for k, v in V3.items() if k != "root"}
    for old, new in zip(V3["root"]["children"], ORIG["root"]["children"]):
        assert (old == new) is (old["id"] != "g6"), old["id"]
    g6 = ORIG["root"]["children"][5]
    assert g6["label"] == "⑥ A 大於 D（稅前淨利）"
    f, p = g6["children"]
    assert f["left"]["expression"] == p["left"]["expression"] == "operating_cash_flow - pretax_income"
    assert (f["left"]["transform"], p["left"]["transform"]) == ("min", "mean")
    assert f["left"]["periods"] == p["left"]["periods"] == 5 and f["operator"] == p["operator"] == ">"
    text = json.dumps(g6, ensure_ascii=False)
    for gone in ("cash_dividend_per_share", "shares_outstanding", "股利"):
        assert gone not in text


def test_a_and_d_share_the_same_unit():
    assert RAW_FIELDS["operating_cash_flow"][2] == RAW_FIELDS["pretax_income"][2] == "千元"


@pytest.mark.parametrize("a, d, expected", [
    ([10, 12, 11, 15, 20], [5, 6, 7, 8, 9], ("pass", "pass")),          # every year A > D
    ([10, 3, 11, 15, 20], [5, 6, 7, 8, 9], ("fail", "pass")),           # one year A < D, 5-year mean still A > D
    ([2, 3, 4, 5, 6], [5, 6, 7, 8, 9], ("fail", "fail")),               # never
    ([10, 9, 11, 15, 20], [5, 9, 7, 8, 9], ("fail", "pass")),           # A = D in one year: strict ">" fails
    ([7, 7, 7, 7, 7], [7, 7, 7, 7, 7], ("fail", "fail")),               # A = D every year
    ([-5, -4, -6, -3, -2], [-8, -9, -7, -6, -5], ("pass", "pass")),     # both negative, A > D: kept, not excluded
])
def test_c6_strict_and_loose(a, d, expected):
    assert _c6(_engine(a, d)) == expected


@pytest.mark.parametrize("a, d", [
    ([10, 12, 11, 15, 20], [5, 6, None, 8, 9]),     # D missing one year
    ([10, None, 11, 15, 20], [5, 6, 7, 8, 9]),      # A missing one year
])
def test_c6_missing_is_missing_not_zero(a, d):
    eng = _engine(a, d)
    assert _c6(eng) == ("missing", "missing")
    leaf = eng.evaluate_leaf(next(c for c in eng.conditions if c.id == "c6f"), "X").public()
    assert "無資料" in leaf["left"]["reason"]
    r = evaluate_company(eng, "X")
    assert r["missing"] >= 2 and r["score_coverage"] < 1          # excluded from the score, not counted as 0


def test_c6_uses_only_reports_available_on_the_selection_date():
    years = [2018, 2019, 2020, 2021, 2022, 2023]
    a = [10, 10, 10, 10, 10, -999]                 # FY2023 would fail every year-check
    d = [5, 5, 5, 5, 5, 0]
    before = _engine(a, d, years, as_of=date(2024, 3, 30))    # FY2023 annual report not yet due
    assert _c6(before) == ("pass", "pass")
    leaf = before.evaluate_leaf(next(c for c in before.conditions if c.id == "c6f"), "X").public()
    assert leaf["left"]["periods"] == ["2018", "2019", "2020", "2021", "2022"]
    after = _engine(a, d, years, as_of=date(2024, 4, 1))
    assert _c6(after) == ("fail", "fail")
