"""FinMind mapping: units, YTD cash-flow splitting, annual aggregation, dividends, source isolation.

Inputs are tiny hand-made rows in FinMind's long format (no network access).
"""

from datetime import date

import pytest

from app.data.finmind import _dividends_by_year, build_company, company_info

QE = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def rows(year, values_by_q, per_type):
    out = []
    for q, v in values_by_q.items():
        for t, scale in per_type.items():
            out.append({"date": f"{year}-{QE[q]}", "type": t, "value": v * scale, "origin_name": t})
    return out


def make(dividends=None):
    # income: single-quarter revenue 100,200,300,400 (NTD thousands × 1000), EPS 1..4
    income = rows(2024, {1: 1, 2: 2, 3: 3, 4: 4}, {"Revenue": 100_000, "EPS": 1,
                                                   "EquityAttributableToOwnersOfParent": 10_000})
    income.append({"date": "2024-03-31", "type": "Revenue_per", "value": 99.0, "origin_name": "x"})  # ignored
    balance = rows(2024, {1: 1, 2: 1, 3: 1, 4: 1}, {"TotalAssets": 1_000_000, "Liabilities": 400_000,
                                                    "EquityAttributableToOwnersOfParent": 600_000,
                                                    "OrdinaryShare": 50_000, "LongtermBorrowings": 70_000})
    # cash flow is year-to-date: OCF 10, 25, 45, 70  -> single quarters 10, 15, 20, 25
    cf = rows(2024, {1: 10, 2: 25, 3: 45, 4: 70}, {"CashFlowsFromOperatingActivities": 1000,
                                                   "PropertyAndPlantAndEquipment": -100})
    price = [{"date": "2024-12-30", "close": 50.0}, {"date": "2025-01-02", "close": 99.0}]
    info = {"stock_name": "測試", "industry": "半導體業", "market": "上市"}
    return build_company("9999", info, income, balance, cf, price, dividends or [])


def test_units_and_quarterly_split():
    ci = make()
    q = {r["fiscal_quarter"]: r for r in ci.quarterly}
    assert q[1]["revenue"] == pytest.approx(100)        # NTD -> thousand NTD
    assert [q[i]["operating_cash_flow"] for i in range(1, 5)] == pytest.approx([10, 15, 20, 25])
    assert q[2]["capex"] == pytest.approx(1.5)          # sign flipped: capex stored as a positive outflow
    assert q[1]["shares_outstanding"] == pytest.approx(5)   # 50,000 NTD capital / NT$10 par / 1000
    assert q[1]["interest_bearing_debt"] == pytest.approx(70)
    assert q[4]["close_price"] == 50.0
    assert q[1]["cash_dividend_per_share"] is None


def test_annual_aggregation():
    a = make().annual[0]
    assert a["fiscal_year"] == 2024 and a["fiscal_quarter"] == 0 and a["period_end"] == date(2024, 12, 31)
    assert a["revenue"] == pytest.approx(1000)          # sum of four single quarters
    assert a["eps"] == pytest.approx(10)
    assert a["operating_cash_flow"] == pytest.approx(70)    # Q4 year-to-date value
    assert a["total_assets"] == pytest.approx(1000)     # Q4 balance
    assert a["close_price"] == 50.0                     # last close on/before 12-31


def test_missing_quarter_breaks_split_and_annual():
    ci = make()
    # drop Q2 from every source and rebuild: Q3 cash flow can't be split, FY revenue can't be summed
    def without_q2(rs):
        return [r for r in rs if not r["date"].endswith("06-30")]
    income = rows(2024, {1: 1, 3: 3, 4: 4}, {"Revenue": 100_000})
    cf = without_q2(rows(2024, {1: 10, 2: 25, 3: 45, 4: 70}, {"CashFlowsFromOperatingActivities": 1000}))
    ci = build_company("9999", {"stock_name": "x", "industry": "y", "market": "上市"}, income, [], cf, [], [])
    q = {r["fiscal_quarter"]: r for r in ci.quarterly}
    assert q[3]["operating_cash_flow"] is None
    assert ci.annual[0]["revenue"] is None
    assert ci.annual[0]["operating_cash_flow"] == pytest.approx(70)   # Q4 YTD still valid for the year


def test_dividends_by_earnings_year():
    divs = [{"year": "113年第1季", "CashEarningsDistribution": 4.0, "CashStatutorySurplus": 0.0},
            {"year": "113年第2季", "CashEarningsDistribution": 4.0},
            {"year": "112年", "CashEarningsDistribution": 3.0, "CashStatutorySurplus": 0.5},
            {"year": "", "CashEarningsDistribution": 9.0}]
    assert _dividends_by_year(divs) == {2024: 8.0, 2023: 3.5}
    a = make(dividends=divs).annual[0]
    assert a["cash_dividend_per_share"] == pytest.approx(8.0)


def test_company_info_prefers_specific_industry():
    info = company_info([
        {"stock_id": "2330", "stock_name": "台積電", "industry_category": "電子工業", "type": "twse"},
        {"stock_id": "2330", "stock_name": "台積電", "industry_category": "半導體業", "type": "twse"},
        {"stock_id": "9999", "stock_name": "興櫃", "industry_category": "其他", "type": "emerging"},
    ])
    assert info["2330"]["industry"] == "半導體業" and info["2330"]["market"] == "上市"
    assert "9999" not in info


def test_non_standard_par_value_uses_net_income_over_eps():
    income = rows(2024, {1: 1, 2: 1, 3: 1, 4: 1}, {"EquityAttributableToOwnersOfParent": 2_000_000, "EPS": 4})
    balance = rows(2024, {4: 1}, {"OrdinaryShare": 1_000_000})
    ci = build_company("2327", {"stock_name": "國巨*", "industry": "電子零組件業", "market": "上市"},
                       income, balance, [], [], [])
    q4 = [r for r in ci.quarterly if r["fiscal_quarter"] == 4][0]
    assert q4["shares_outstanding"] == pytest.approx(500)   # 2,000 thousand NTD ÷ 4 NTD = 500 thousand shares
    assert any("面額" in n for n in ci.notes)


def test_industry_variants_merged_and_all_codes_filtered():
    from app.data.finmind import all_company_codes
    info = company_info([
        {"stock_id": "2301", "stock_name": "甲", "industry_category": "其他電子業", "type": "twse"},
        {"stock_id": "3001", "stock_name": "乙", "industry_category": "其他電子類", "type": "tpex"},
        {"stock_id": "2881", "stock_name": "金", "industry_category": "金融保險", "type": "twse"},
        {"stock_id": "0050", "stock_name": "ETF", "industry_category": "ETF", "type": "twse"},
        {"stock_id": "9105", "stock_name": "DR", "industry_category": "存託憑證", "type": "twse"},
    ])
    assert info["3001"]["industry"] == "其他電子業"
    assert all_company_codes(info) == ["2301", "3001"]


def test_quota_wait_then_retry(tmp_path, monkeypatch):
    from app.data import finmind as fm
    calls = {"n": 0}

    def fake_fetch(self, *a):
        calls["n"] += 1
        if calls["n"] == 1:
            raise fm.QuotaExceeded("limit")
        return [{"ok": 1}]

    monkeypatch.setattr(fm.FinMindClient, "_fetch", fake_fetch)
    monkeypatch.setattr(fm.time, "sleep", lambda s: None)
    c = fm.FinMindClient(cache_dir=tmp_path, wait_on_quota=True, log=lambda m: None)
    assert c.get("X", "1") == [{"ok": 1}] and calls["n"] == 2
    assert c.get("X", "1") == [{"ok": 1}] and calls["n"] == 2      # cached
    c2 = fm.FinMindClient(cache_dir=tmp_path, wait_on_quota=False, refresh=True)
    calls["n"] = 0
    with pytest.raises(fm.QuotaExceeded):
        c2.get("X", "1")
