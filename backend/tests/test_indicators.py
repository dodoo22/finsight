import pytest

from tests.helpers import make_dataset

BASE = dict(revenue=1000, gross_profit=400, operating_income=200, net_income=150, pretax_income=190, income_tax=40,
            total_assets=2000, total_liabilities=800, equity=1200, current_assets=600, current_liabilities=300,
            inventory=100, cash=200, interest_bearing_debt=400, interest_expense=10, operating_cash_flow=180,
            capex=50, eps=1.5, close_price=30, shares_outstanding=100, cash_dividend_per_share=1.2,
            non_operating_income=0)


def ds_two_years():
    y1 = dict(BASE, equity=1000, total_assets=1800, revenue=800, net_income=100, eps=1.0, cash=150,
              interest_bearing_debt=350)
    return make_dataset({"A": {"annual": {2023: y1, 2024: BASE}}}, [2023, 2024])


def v(ds, metric, idx=1, freq="annual", code="A"):
    return ds.point(code, metric, freq, idx)


def test_margins_and_ratios():
    ds = ds_two_years()
    assert v(ds, "gross_margin").value == pytest.approx(40.0)
    assert v(ds, "operating_margin").value == pytest.approx(20.0)
    assert v(ds, "net_margin").value == pytest.approx(15.0)
    assert v(ds, "debt_ratio").value == pytest.approx(40.0)
    assert v(ds, "current_ratio").value == pytest.approx(2.0)
    assert v(ds, "quick_ratio").value == pytest.approx((600 - 100) / 300)
    assert v(ds, "equity_multiplier").value == pytest.approx(2000 / 1200)
    assert v(ds, "free_cash_flow").value == pytest.approx(130)
    assert v(ds, "interest_coverage").value == pytest.approx((190 + 10) / 10)
    assert v(ds, "ocf_to_net_income").value == pytest.approx(1.2)
    assert v(ds, "pe").value == pytest.approx(20.0)
    assert v(ds, "pb").value == pytest.approx(30 / 12)
    assert v(ds, "dividend_yield").value == pytest.approx(4.0)


def test_roe_uses_average_equity_and_needs_opening_balance():
    ds = ds_two_years()
    assert v(ds, "roe").value == pytest.approx(150 / 1100 * 100)
    assert v(ds, "roa").value == pytest.approx(150 / 1900 * 100)
    first = v(ds, "roe", idx=0)
    assert first.value is None and first.code == "insufficient_history"


def test_roic_definition():
    ds = ds_two_years()
    t = 40 / 190
    nopat = 200 * (1 - t)
    ic = ((1200 + 400 - 200) + (1000 + 350 - 150)) / 2
    assert v(ds, "roic").value == pytest.approx(nopat / ic * 100)


def test_growth_rates():
    ds = ds_two_years()
    assert v(ds, "revenue_growth").value == pytest.approx(25.0)
    assert v(ds, "net_income_growth").value == pytest.approx(50.0)
    assert v(ds, "eps_growth").value == pytest.approx(50.0)


def test_invalid_denominators_become_missing_not_zero():
    y1 = dict(BASE, net_income=-50, eps=-0.5)
    y2 = dict(BASE, net_income=80, eps=-0.1, interest_expense=0, pretax_income=-5)
    ds = make_dataset({"A": {"annual": {2023: y1, 2024: y2}}}, [2023, 2024])
    pe = v(ds, "pe")
    assert pe.value is None and pe.code == "invalid_denominator"
    assert v(ds, "net_income_growth").value is None  # base year loss → growth meaningless
    assert v(ds, "interest_coverage").value is None  # no interest expense → not applicable
    assert v(ds, "non_operating_ratio").value is None  # pre-tax ≤ 0


def test_missing_input_reason_recorded():
    ds = make_dataset({"A": {"annual": {2024: dict(BASE, operating_cash_flow=None)}}}, [2024])
    p = ds.point("A", "free_cash_flow", "annual", 0)
    assert p.value is None and p.code == "missing_input" and "營業活動現金流" in p.reason


def test_absent_period_is_not_reported():
    ds = make_dataset({"A": {"annual": {2024: BASE}}}, [2023, 2024])
    assert ds.point("A", "revenue", "annual", 0).code == "not_reported"


def test_quarterly_annualisation_and_ttm_pe():
    qs = ["2024Q1", "2024Q2", "2024Q3", "2024Q4"]
    q = {lbl: dict(BASE, net_income=30, eps=0.25, equity=1000, total_assets=2000) for lbl in qs}
    ds = make_dataset({"A": {"annual": {2024: BASE}, "quarterly": q}}, [2024], qs)
    assert ds.point("A", "roe", "quarterly", 3).value == pytest.approx(30 * 4 / 1000 * 100)
    assert ds.point("A", "pe", "quarterly", 3).value == pytest.approx(30 / 1.0)
    assert ds.point("A", "pe", "quarterly", 2).value is None  # TTM needs four quarters
    assert "dividend_yield" not in ds.companies["A"].metrics["quarterly"]


def test_pe_ignores_float_noise_in_quarterly_eps_sum():
    # 0.1 + 0.2 + (-0.3) + 0 sums to ~5.6e-17, not a positive EPS: P/E must be missing, not ~1e18
    q = {f"2024Q{k}": dict(BASE, eps=e, close_price=50) for k, e in zip(range(1, 5), [0.1, 0.2, -0.3, 0.0])}
    ds = make_dataset({"A": {"quarterly": q}}, [], ["2024Q1", "2024Q2", "2024Q3", "2024Q4"])
    p = ds.point("A", "pe", "quarterly", 3)
    assert p.value is None and p.code == "invalid_denominator"
