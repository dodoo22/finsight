"""Research Lab: point-in-time cut, Piotroski signals, portfolio accounting, statistics and experiment variants.
Hand-made data only (no network, no database)."""

from datetime import date

import numpy as np
import pytest

from app.lab import conditions, market, piotroski, pit, portfolio, quality, stats, weights
from app.lab.selection import SelectionRule, score_strategy, select
from app.rules.schema import StrategyDefinition
from tests.helpers import cmp, make_dataset, strategy

YEARS = [2019, 2020, 2021, 2022, 2023]


def _fin(ni, assets, ocf=None, rev=100.0, gp=30.0, tl=50.0, cl=20.0, ca=40.0, shares=1000.0, equity=None):
    return {"net_income": ni, "total_assets": assets, "operating_cash_flow": ocf if ocf is not None else ni * 1.2,
            "revenue": rev, "gross_profit": gp, "total_liabilities": tl, "current_liabilities": cl,
            "current_assets": ca, "shares_outstanding": shares, "equity": equity if equity is not None else assets - tl}


@pytest.fixture(autouse=True)
def no_market(monkeypatch):
    """Default: no cached prices or dividends unless a test provides them."""
    monkeypatch.setattr(market, "prices", lambda code: ())
    monkeypatch.setattr(market, "dividends", lambda code: None)


# ------------------------------------------------------------------ point in time
def test_statutory_deadlines():
    assert pit.available_on(2022, 0) == date(2023, 3, 31)
    assert pit.available_on(2023, 1) == date(2023, 5, 15)
    assert pit.available_on(2023, 2) == date(2023, 8, 14)
    assert pit.available_on(2023, 3) == date(2023, 11, 14)
    assert pit.available_on(2023, 4) == date(2024, 3, 31)


def test_pit_hides_reports_not_yet_due_and_future_changes_do_not_leak():
    spec = {"A": {"annual": {y: _fin(10 + y - 2019, 100 + 10 * (y - 2019)) for y in YEARS}}}
    ds = make_dataset(spec, YEARS)
    before = pit.build_pit(ds, date(2023, 3, 30))
    after = pit.build_pit(ds, date(2023, 3, 31))
    assert before.periods["annual"][-1] == "2021" and after.periods["annual"][-1] == "2022"
    # change the 2022 and 2023 statements: a selection before 2023-03-31 must not see any difference
    spec2 = {"A": {"annual": {**spec["A"]["annual"], 2022: _fin(-999, 1), 2023: _fin(-999, 1)}}}
    ds2 = make_dataset(spec2, YEARS)
    d = StrategyDefinition.model_validate(strategy(cmp("a", "roa", ">", 0)))
    r1 = score_strategy(pit.build_pit(ds, date(2023, 3, 30)), d)
    r2 = score_strategy(pit.build_pit(ds2, date(2023, 3, 30)), d)
    assert r1[0]["classification"] == r2[0]["classification"] == "full"
    assert r1[0]["metrics"] == r2[0]["metrics"]
    assert score_strategy(pit.build_pit(ds2, date(2023, 4, 1)), d)[0]["classification"] == "fail"


def test_pit_first_fiscal_year_hides_older_statements():
    ds = make_dataset({"A": {"annual": {y: _fin(10, 100) for y in YEARS}}}, YEARS)
    p = pit.build_pit(ds, date(2024, 6, 1), fy_start=2021)
    assert p.periods["annual"] == ["2021", "2022", "2023"]
    # growth for the first kept year needs the hidden 2020 statement -> missing
    assert p.point("A", "net_income_growth", "annual", 0).value is None


def test_pit_dividend_only_counts_announced_records(monkeypatch):
    recs = [{"year": "111年", "CashEarningsDistribution": 3.0, "AnnouncementDate": "2023-03-10"},
            {"year": "111年", "CashEarningsDistribution": 1.0, "AnnouncementDate": "2023-05-20"}]
    monkeypatch.setattr(market, "dividends", lambda code: tuple(recs))
    assert pit.announced_cash_dividend("A", 2022, date(2023, 4, 1)) == (3.0, "announced")
    assert pit.announced_cash_dividend("A", 2022, date(2023, 6, 1)) == (4.0, "announced")
    assert pit.announced_cash_dividend("A", 2022, date(2023, 3, 1))[0] is None  # not announced yet: missing, not 0
    assert pit.announced_cash_dividend("A", 2021, date(2023, 3, 1)) == (0.0, "none_paid")


def test_pit_before_first_annual_report_is_refused():
    ds = make_dataset({"A": {"annual": {y: _fin(10, 100) for y in YEARS}}}, YEARS)
    with pytest.raises(ValueError, match="尚無任何可取得的年度財報"):
        pit.build_pit(ds, date(2020, 3, 1))


# ------------------------------------------------------------------ Piotroski
def test_piotroski_all_nine_signals():
    good = {2021: _fin(5, 100, ocf=6, rev=100, gp=20, tl=60, cl=20, ca=30, shares=1000),
            2022: _fin(8, 100, ocf=9, rev=110, gp=25, tl=55, cl=20, ca=35, shares=1000),
            2023: _fin(12, 105, ocf=15, rev=130, gp=33, tl=50, cl=20, ca=40, shares=1000)}
    bad = {2021: _fin(12, 100, ocf=15, rev=130, gp=40, tl=40, cl=20, ca=40, shares=1000),
           2022: _fin(8, 100, ocf=9, rev=110, gp=30, tl=50, cl=20, ca=35, shares=1000),
           2023: _fin(-3, 105, ocf=-5, rev=100, gp=20, tl=70, cl=20, ca=30, shares=1200)}
    ds = make_dataset({"G": {"annual": good}, "B": {"annual": bad}}, [2021, 2022, 2023])
    g = piotroski.fscore(ds, "G")
    assert g["complete"] and g["f_score"] == 9, g["signals"]
    b = piotroski.fscore(ds, "B")
    assert b["complete"] and b["f_score"] == 0, b["signals"]
    # ROA uses beginning-of-year assets: 12 / 100
    assert g["inputs"]["roa"] == pytest.approx(0.12)


def test_piotroski_missing_input_is_missing_not_zero_and_stock_dividend_is_not_an_offering(monkeypatch):
    rows = {2021: _fin(5, 100), 2022: _fin(6, 100), 2023: {**_fin(7, 100, shares=1100), "gross_profit": None}}
    ds = make_dataset({"X": {"annual": rows}}, [2021, 2022, 2023])
    monkeypatch.setattr(market, "dividends", lambda code: (
        {"StockEarningsDistribution": 1.0, "StockExDividendTradingDate": "2023-07-01"},))  # 10 % stock dividend
    f = piotroski.fscore(ds, "X")
    assert f["signals"]["f_dmargin"] is None and not f["complete"] and f["available"] == 8
    assert f["signals"]["eq_offer"] == 1


# ------------------------------------------------------------------ portfolio
def _px(*pairs):
    return tuple((d, float(c)) for d, c in pairs)


def test_portfolio_books_dividends_and_drawdown_on_value(monkeypatch):
    px = {"A": _px(("2024-01-02", 100), ("2024-06-14", 100), ("2024-06-17", 90), ("2024-12-31", 95)),
          "B": _px(("2024-01-02", 50), ("2024-06-14", 40), ("2024-12-31", 55))}
    monkeypatch.setattr(market, "prices", lambda c: px.get(c, ()))
    monkeypatch.setattr(market, "dividends", lambda c: ({"CashEarningsDistribution": 10.0,
                                                        "CashExDividendTradingDate": "2024-06-17"},) if c == "A" else ())
    r = portfolio.simulate({"A": 1, "B": 1}, date(2024, 1, 1), date(2024, 12, 31), 100_000, include_fees=False)
    a = next(p for p in r["positions"] if p["code"] == "A")
    assert a["shares"] == 500 and a["cash_dividends"] == 5000
    assert a["return_pct"] == pytest.approx((500 * 95 + 5000) / 50_000 * 100 - 100)
    # final value = 500*95 + 5000 + 1000*55 = 107,500
    assert r["total_return_pct"] == pytest.approx(7.5)
    # worst day 2024-06-14: 500*100 + 1000*40 = 90,000 -> -10 % (the ex-dividend drop is offset by cash)
    assert r["max_drawdown_pct"] == pytest.approx(-10.0)


def test_portfolio_excludes_without_prices_and_flags_jumps_and_gaps(monkeypatch):
    px = {"A": _px(("2024-01-02", 100), ("2024-01-03", 50), ("2024-03-01", 52)),
          "C": _px(("2024-05-01", 10), ("2024-12-31", 10))}  # no price near the start
    monkeypatch.setattr(market, "prices", lambda c: px.get(c, ()))
    r = portfolio.simulate({"A": 1, "C": 1}, date(2024, 1, 1), date(2024, 12, 31), 100_000, include_fees=True)
    pa = next(p for p in r["positions"] if p["code"] == "A")
    pc = next(p for p in r["positions"] if p["code"] == "C")
    assert pc["excluded"] and "股價" in pc["excluded"]
    assert any("股本變動" in f for f in pa["flags"]) and any("可能下市或停牌" in f for f in pa["flags"])
    assert r["invested_count"] == 1 and r["excluded_count"] == 1
    assert pa["cost"] == 499 * 100 + 71  # 0.1425 % fee, truncated


def test_fee_minimum():
    assert portfolio.fee(1000, True) == 20 and portfolio.fee(100_000, True) == 142 and portfolio.fee(5, False) == 0


def test_nav_stats_known_values():
    vals = [("2024-01-01", 100.0), ("2024-07-01", 120.0), ("2025-01-01", 90.0), ("2025-01-01", 110.0)]
    s = portfolio.nav_stats(vals, 100.0)
    assert s["total_return_pct"] == pytest.approx(10.0)
    assert s["max_drawdown_pct"] == pytest.approx(-25.0)


# ------------------------------------------------------------------ statistics and selection
def test_spearman_and_jaccard_and_terciles():
    r = stats.spearman([1, 2, 3, 4, 5, 6], [2, 4, 6, 8, 10, 12])
    assert r["rho"] == 1.0 and r["n"] == 6
    assert stats.spearman([1, 2], [1, 2])["rho"] is None  # too few
    assert stats.jaccard({"a", "b"}, {"b", "c"}) == pytest.approx(1 / 3, abs=1e-4)
    t = stats.terciles([{"code": str(i), "s": i} for i in range(9)], "s")
    assert [x["s"] for x in t["high"]] == [8, 7, 6] and len(t["low"]) == 3


def test_selection_modes():
    rows = [{"code": "a", "classification": "full", "score": 90}, {"code": "b", "classification": "partial", "score": 70},
            {"code": "c", "classification": "partial", "score": 40}, {"code": "d", "classification": "fail", "score": 99}]
    assert [r["code"] for r in select(rows, SelectionRule("full"))] == ["a"]
    assert [r["code"] for r in select(rows, SelectionRule("pass"))] == ["a", "b", "c"]
    assert [r["code"] for r in select(rows, SelectionRule("score", threshold=60))] == ["a", "b"]
    assert [r["code"] for r in select(rows, SelectionRule("top_n", top_n=2))] == ["a", "b"]  # 'd' failed a hard rule


# ------------------------------------------------------------------ condition variants
def test_condition_variants_cover_remove_threshold_type_and_trend():
    base = strategy(cmp("roe", "roe", ">=", 10),
                    {"kind": "trend", "id": "ocf", "type": "soft", "weight": 1, "direction": "increasing", "periods": 4,
                     "left": {"type": "metric", "metric": "operating_cash_flow"}},
                    cmp("zero", "net_income", ">", 0))
    v = conditions.generate_variants(base, {})
    keys = {x["key"] for x in v}
    assert {"remove:roe", "type:roe", "threshold:roe:5.0", "threshold:roe:15.0"} <= keys
    assert {"trend:ocf:4", "trend:ocf:3", "trend:ocf:1", "trend:ocf:overall"} <= keys
    assert not any(k.startswith("threshold:zero") for k in keys)  # zero threshold: only user values
    overall = next(x for x in v if x["key"] == "trend:ocf:overall")["definition"]
    StrategyDefinition.model_validate(overall)  # still a valid strategy
    assert base["root"]["children"][0]["right"]["value"] == 10  # the original is untouched
    custom = conditions.generate_variants(base, {"thresholds": {"zero": [1000.0]}})
    assert any(x["key"] == "threshold:zero:1000.0" for x in custom)


# ------------------------------------------------------------------ weights and missing data
def _rows():
    def c(status, sat):
        return {"status": status, "satisfaction": sat}
    return [{"code": "A", "name": "A", "conditions": {"x": c("pass", 1.0), "y": c("fail", 0.5)}},
            {"code": "B", "name": "B", "conditions": {"x": c("fail", 0.8), "y": c("pass", 1.0)}},
            {"code": "C", "name": "C", "conditions": {"x": c("fail", 0.0), "y": c("missing", None)}}]


def test_scoring_methods():
    sc = weights.Scorer(_rows(), ["x", "y"])
    w = np.array([1.0, 1.0])
    lin = sc.scores(sc.matrix("linear", {}), w)
    assert lin[0] == pytest.approx(75) and lin[1] == pytest.approx(90) and lin[2] == pytest.approx(0)
    binary = sc.scores(sc.matrix("binary", {}), w)
    assert binary[0] == 50 and binary[1] == 50
    disc = sc.scores(sc.matrix("discrete", {"full": 2, "partial": 1, "fail": 0}), w)
    assert disc[0] == pytest.approx(150) and disc[1] == pytest.approx(150) and disc[2] == 0


def test_missing_methods_scores():
    mat = np.array([[1.0, np.nan], [0.5, 0.5]])
    s = quality._method_scores(mat, np.array([1.0, 3.0]))
    assert s["available"][0] == pytest.approx(100) and s["zero"][0] == pytest.approx(25)
    # coverage 0.25 → 0.25 × 100 + 0.75 × mean(100, 50) = 81.25 (shrunk toward the population mean, not equal to "zero")
    assert s["coverage"][0] == pytest.approx(81.25) and s["coverage"][1] == pytest.approx(50)
    assert s["interval_high"][0] == pytest.approx(100) and s["interval_low"][0] == s["zero"][0]
    assert s["interval_low"][1] == s["interval_high"][1] == pytest.approx(50)


def test_weights_experiment_is_reproducible_with_seed():
    spec = {c: {"annual": {y: {**_fin(10 + k, 100), "revenue": 100 + 7 * k + y - 2019} for y in YEARS}}
            for k, c in enumerate("ABCDEFGH")}
    ds = make_dataset(spec, YEARS)
    d = strategy(cmp("roa", "roa", ">", 12, type_="soft", weight=2), cmp("rev", "revenue", ">", 120, type_="soft"))
    cfg = {"top_n": 3, "monte_carlo": {"n": 40, "seed": 3, "spread": 0.5}}
    r1 = weights.run(ds, d, cfg)
    r2 = weights.run(ds, d, cfg)
    assert r1["monte_carlo"]["companies"] == r2["monte_carlo"]["companies"]
    assert r1["population"] == 8 and len(r1["one_at_a_time"]) == 2 * 6
    assert "不代表投資風險" in r1["disclaimer"]
    with pytest.raises(ValueError):
        weights.run(ds, strategy(cmp("roa", "roa", ">", 0)), cfg)  # no soft condition
