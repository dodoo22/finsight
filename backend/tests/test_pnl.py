"""Historical P&L estimate: fills, fees, dividends, edge cases. Hand-made rows, no network."""

from datetime import date

import pytest

from app.backtest.pnl import PnlError, simulate

PRICES = [
    {"date": "2024-01-02", "close": 100.0},
    {"date": "2024-01-03", "close": 0},  # suspended: ignored
    {"date": "2024-01-04", "close": 90.0},
    {"date": "2024-06-03", "close": 120.0},
    {"date": "2024-07-01", "close": 110.0},
    {"date": "2025-01-02", "close": 150.0},
]
DIVS = [
    {"year": "112年第4季", "CashEarningsDistribution": 2.5, "CashStatutorySurplus": 0.5,
     "CashExDividendTradingDate": "2024-06-15", "CashDividendPaymentDate": "2024-07-10",
     "StockEarningsDistribution": 1.0, "StockExDividendTradingDate": "2024-06-15"},
    {"year": "113年第4季", "CashEarningsDistribution": 9.0, "CashExDividendTradingDate": "2025-06-15"},  # after sell
]


def test_shares_no_fees_no_dividends():
    r = simulate(PRICES, DIVS, date(2024, 1, 2), date(2025, 1, 2), shares=1000,
                 include_fees=False, include_dividends=False)
    assert r["buy"]["price"] == 100 and r["sell"]["price"] == 150
    assert r["pnl"] == 50_000 and r["return_pct"] == 50.0
    assert r["dividends"]["cash"] == 0
    assert r["annualized_pct"] == pytest.approx(49.9, abs=0.2)  # 366 days


def test_fees_and_tax():
    r = simulate(PRICES, [], date(2024, 1, 2), date(2025, 1, 2), shares=1000)
    assert r["buy"]["fee"] == 142  # 142.5 truncated
    assert r["sell"]["fee"] == 213  # 213.75 truncated
    assert r["sell"]["tax"] == 450
    assert r["pnl"] == 150_000 - 213 - 450 - (100_000 + 142)


def test_minimum_fee():
    r = simulate(PRICES, [], date(2024, 1, 2), date(2025, 1, 2), shares=1)
    assert r["buy"]["fee"] == 20 and r["sell"]["fee"] == 20


def test_dividends_stock_then_cash_same_day():
    r = simulate(PRICES, DIVS, date(2024, 1, 2), date(2025, 1, 2), shares=1000, include_fees=False)
    # stock dividend NT$1 per share at par 10 -> +100 shares, then cash 3.0 on 1100 shares
    kinds = [e["type"] for e in r["dividends"]["events"]]
    assert kinds == ["stock", "cash"]  # the 2025-06-15 event is after the sale and excluded
    assert r["sell"]["shares"] == 1100
    assert r["dividends"]["cash"] == 3300
    assert r["pnl"] == 1100 * 150 + 3300 - 100_000


def test_amount_converts_to_whole_shares_with_fee():
    r = simulate(PRICES, [], date(2024, 1, 2), date(2025, 1, 2), amount=100_000)
    assert r["buy"]["shares"] == 998  # 998*100 + 142 fee <= 100,000; 999 would not fit
    assert r["buy"]["cost"] <= 100_000


def test_non_trading_days_roll():
    r = simulate(PRICES, [], date(2024, 1, 3), date(2024, 12, 31), shares=10, include_fees=False)
    assert r["buy"]["date"] == "2024-01-04"  # 01-03 has no valid close
    assert r["sell"]["date"] == "2024-07-01"
    assert len(r["notes"]) == 2


def test_drawdown_and_range():
    r = simulate(PRICES, [], date(2024, 1, 2), date(2025, 1, 2), shares=1, include_fees=False)
    assert r["max_drawdown_pct"] == -10.0  # 100 -> 90
    assert r["high"]["price"] == 150 and r["low"]["price"] == 90
    assert r["series"][0]["date"] == "2024-01-02" and r["series"][-1]["date"] == "2025-01-02"


@pytest.mark.parametrize("kw,msg", [
    ({"buy": date(2023, 1, 1)}, "股價資料從"),
    ({"buy": date(2026, 1, 1)}, "晚於最後一筆"),
    ({"buy": date(2024, 7, 1), "sell": date(2024, 6, 30)}, "必須晚於"),
    ({"buy": date(2024, 1, 2), "amount": 50.0, "shares": None}, "金額不足"),
])
def test_errors(kw, msg):
    args = {"shares": 1, **kw}
    if "amount" in kw:
        args["shares"] = kw["shares"]
    with pytest.raises(PnlError, match=msg):
        simulate(PRICES, [], args.pop("buy"), args.pop("sell", None), **args)


def test_requires_exactly_one_of_amount_or_shares():
    with pytest.raises(PnlError):
        simulate(PRICES, [], date(2024, 1, 2), amount=1000, shares=10)


def test_same_day_valuation_for_a_position_just_bought():
    with pytest.raises(PnlError):
        simulate(PRICES, [], date(2025, 1, 2), shares=1000)
    r = simulate(PRICES, [], date(2025, 1, 2), shares=1000, allow_same_day=True)
    assert r["holding_days"] == 0 and r["buy"]["date"] == r["sell"]["date"] == "2025-01-02"
    assert r["pnl"] == -(r["buy"]["fee"] + r["sell"]["fee"] + r["sell"]["tax"])  # only the trading costs so far
    assert r["annualized_pct"] is None and r["max_drawdown_pct"] == 0


def test_market_refresh_keeps_cache_on_empty_or_failed_answers(tmp_path, monkeypatch):
    import json
    import os

    from app.api import companies
    from app.data import finmind

    monkeypatch.setattr(finmind, "CACHE_DIR", tmp_path)
    old = [{"date": "2024-01-02", "close": 100.0}]
    paths = [tmp_path / f"{d}_9999_{finmind.START_DATE}.json" for d in companies.MARKET_DATASETS]
    for p in paths:
        p.write_text(json.dumps(old))
        os.utime(p, (0, 0))  # very old copy

    monkeypatch.setattr(finmind.FinMindClient, "_fetch", lambda self, *a: [])
    companies._refresh_market("9999")
    assert json.loads(paths[0].read_text()) == old  # an empty answer never wipes the cache

    def quota(self, *a):
        raise finmind.QuotaExceeded("quota")
    for p in paths:
        os.utime(p, (0, 0))
    monkeypatch.setattr(finmind.FinMindClient, "_fetch", quota)
    companies._refresh_market("9999")
    assert json.loads(paths[0].read_text()) == old

    new = old + [{"date": "2024-01-03", "close": 101.0}]
    monkeypatch.setattr(finmind.FinMindClient, "_fetch", lambda self, *a: new)
    companies._refresh_market("9999")
    assert json.loads(paths[0].read_text()) == new
    companies._refresh_market("9999")  # fresh now: no fetch needed


def test_drawdown_counts_dividends_received():
    prices = [{"date": "2024-01-02", "close": 100.0}, {"date": "2024-06-14", "close": 100.0},
              {"date": "2024-06-17", "close": 90.0}, {"date": "2024-12-31", "close": 90.0}]
    divs = [{"year": "112年", "CashEarningsDistribution": 10.0, "CashExDividendTradingDate": "2024-06-17"}]
    r = simulate(prices, divs, date(2024, 1, 2), date(2024, 12, 31), shares=1000, include_fees=False)
    assert r["max_drawdown_pct"] == 0  # 100 -> 90 ex-dividend, but NT$10 per share was received
    r = simulate(prices, divs, date(2024, 1, 2), date(2024, 12, 31), shares=1000, include_fees=False,
                 include_dividends=False)
    assert r["max_drawdown_pct"] == -10.0


def test_corporate_action_jump_is_flagged():
    prices = [{"date": "2024-01-02", "close": 100.0}, {"date": "2024-01-03", "close": 40.0},
              {"date": "2024-02-01", "close": 41.0}]
    r = simulate(prices, [], date(2024, 1, 2), date(2024, 2, 1), shares=10, include_fees=False)
    assert any("股本變動" in n for n in r["notes"])
