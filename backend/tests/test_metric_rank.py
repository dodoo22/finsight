"""單一財務指標排名基準 and the common valid sample of strategy comparisons (hand-made data, no network)."""

from datetime import date

import pytest

from app.lab import backtest, compare, market, metric_rank, pit
from app.lab.selection import SelectionRule
from app.rules.schema import StrategyDefinition
from tests.helpers import cmp, make_dataset, strategy

YEARS = [2020, 2021, 2022, 2023]


@pytest.fixture(autouse=True)
def no_market(monkeypatch):
    monkeypatch.setattr(market, "prices", lambda code: ())
    monkeypatch.setattr(market, "dividends", lambda code: None)
    monkeypatch.setattr(market, "benchmark", lambda: (None, "測試不提供"))


def _fin(ni, equity=100.0, assets=200.0):
    return {"net_income": ni, "equity": equity, "total_assets": assets, "total_liabilities": assets - equity}


def _ds(spec_2023: dict, earlier: dict | None = None):
    spec = {}
    for code, v in spec_2023.items():
        rows = {y: _fin(10) for y in YEARS[:-1]}
        rows[2023] = v
        for y, vv in (earlier or {}).get(code, {}).items():
            rows[y] = vv
        spec[code] = {"annual": rows}
    return make_dataset(spec, YEARS)


def test_ranks_raw_values_keeps_negatives_and_excludes_missing_with_reason():
    ds = _ds({"A": _fin(30), "B": _fin(-20), "C": _fin(5), "D": _fin(None), "E": _fin(5)})
    rows = metric_rank.score_metric(ds, "metric:roe:desc")
    by = {r["code"]: r for r in rows}
    assert [r["code"] for r in rows] == ["A", "C", "E", "B", "D"]
    assert by["B"]["metric_value"] < 0 and by["B"]["score"] == 0.0        # negative kept, ranked last, not zeroed
    assert by["C"]["score"] == by["E"]["score"] == 50.0                    # equal values share one score
    assert by["A"]["score"] == 100.0
    assert by["D"]["score"] is None and by["D"]["classification"] == "insufficient" and by["D"]["missing_reason"]
    assert [r["code"] for r in metric_rank.select_top(rows, 2)] == ["A", "C"]
    rep = metric_rank.report(rows, "metric:roe:desc")
    assert (rep["ranked"], rep["negative"], rep["missing"]) == (4, 1, 1) and rep["missing_companies"][0]["code"] == "D"
    asc = metric_rank.score_metric(ds, "metric:roe:asc")
    assert [r["code"] for r in asc][:2] == ["B", "C"]


def test_point_in_time_uses_only_reports_available_on_the_selection_date():
    ds = _ds({"A": _fin(90), "B": _fin(1)}, earlier={"A": {2022: _fin(1)}, "B": {2022: _fin(50)}})
    before = metric_rank.score_metric(pit.build_pit(ds, date(2024, 3, 30)), "metric:roe:desc")
    after = metric_rank.score_metric(pit.build_pit(ds, date(2024, 3, 31)), "metric:roe:desc")
    assert before[0]["code"] == "B" and before[0]["metric_period"] == "2022"   # FY2023 not yet due
    assert after[0]["code"] == "A" and after[0]["metric_period"] == "2023"


def test_key_parsing_and_presets():
    assert metric_rank.parse("metric:fcf_margin:desc") == ("fcf_margin", "desc")
    for bad in ("metric:roe", "metric:roe:up", "metric:revenue:desc", "metric:nope:desc", "roe"):
        with pytest.raises(ValueError):
            metric_rank.parse(bad)
    assert [b["name"] for b in metric_rank.baselines()] == ["ROE 單一指標排名", "ROA 單一指標排名"]
    keys = {m["key"] for m in metric_rank.metric_choices()}
    assert {"roe", "roa", "operating_margin", "fcf_margin"} <= keys and "revenue" not in keys
    assert next(m for m in metric_rank.metric_choices() if m["key"] == "debt_ratio")["default_direction"] == "asc"


def test_backtest_top_n_and_common_sample():
    ds = _ds({"A": _fin(30), "B": _fin(-20), "C": _fin(5), "D": _fin(None)})
    p = backtest.BacktestParams(as_of=date(2024, 6, 1), end=date(2024, 12, 31), selection=SelectionRule("top_n", top_n=2))
    r = backtest.run_period(ds, "metric:roe:desc", p)
    assert [x["code"] for x in r["selected"]] == ["A", "C"]
    assert r["metric_rank"]["missing"] == 1 and "前 2 名" in r["selection_rule"]
    # common sample: the rule strategy (ROA) cannot score C (no total assets); the ROE ranking has no value for D
    rules = StrategyDefinition.model_validate(strategy(cmp("x", "roa", ">", 0, type_="soft")))
    ds2 = _ds({"A": _fin(30), "B": _fin(-20), "C": {**_fin(5), "total_assets": None}, "D": _fin(None)})
    sts = [{"key": "s1", "name": "規則", "definition": rules},
           {"key": "metric:roe:desc", "name": "ROE", "definition": "metric:roe:desc"}]
    info, scored, common = compare.common_sample(ds2, sts, p)
    assert common == {"A", "B"}                       # C: rule strategy cannot score it; D: no ROE
    assert (info["universe"], info["common"], info["excluded"]) == (4, 2, 2)
    out = compare.run(ds2, sts, p, common_only=True)
    roe = next(x for x in out["strategies"] if x["key"] == "metric:roe:desc")
    assert roe["codes"] == ["A", "B"] and out["common_sample"]["common"] == 2
    assert "population" in roe and "spearman_roe_next" in roe["population"]
    assert compare.run(ds2, sts, p)["common_sample"] == {"enabled": False}


def test_company_panel_keeps_whole_population_and_leaves_missing_empty():
    from app.lab import panel
    ds = _ds({"A": _fin(30), "B": _fin(-20), "C": {**_fin(5), "total_assets": None}, "D": _fin(None)})
    rules = StrategyDefinition.model_validate(strategy(cmp("x", "roa", ">", 0, type_="soft"), cmp("h", "roe", ">", 0)))
    sts = [{"key": "s1", "id": 1, "name": "規則", "definition": rules},
           {"key": "metric:roe:desc", "name": "ROE", "definition": "metric:roe:desc"}]
    base = backtest.BacktestParams(as_of=date(2024, 6, 1), end=date(2024, 12, 31), selection=SelectionRule("top_n", top_n=1))
    cols, rows, doc = panel.build(ds, sts, [(date(2024, 6, 1), date(2024, 12, 31))], base, common_only=True, experiment_id=9)
    by = {r["code"]: r for r in rows}
    assert set(by) == {"A", "B", "C", "D"}                                   # whole population, not only the selected one
    assert by["A"]["s1_selected"] is True and by["B"]["s1_selected"] is False
    assert by["B"]["s1_hard_pass"] is False and by["B"]["s1_exclusion_reason"] == "未通過硬性條件"
    assert by["B"]["pit_roe"] < 0 and by["B"]["rank_roe_desc_value"] < 0       # negatives kept
    assert by["D"]["pit_roe"] is None and "roe" in by["D"]["pit_missing_reasons"]  # missing stays empty, with a reason
    assert by["D"]["rank_roe_desc_in_analysis_population"] is False and by["D"]["rank_roe_desc_exclusion_reason"]
    assert by["D"]["s1_x"] in ("missing", "pass", "fail") and by["C"]["s1_x"] == "missing"
    assert by["A"]["post_return_pct"] is None and by["A"]["post_return_missing_reason"]  # no prices in tests → empty
    assert by["C"]["in_common_sample"] is False and by["A"]["in_common_sample"] is True
    timing = {d["column"]: d["timing"] for d in doc}
    assert timing["pit_roe"] == "選股日可得" and timing["post_roe_next"] == "後續觀察"
    assert set(cols) >= {"pit_f_score", "post_roa_next", "s1_hard_status", "s1_h", "rank_roe_desc_percentile"}
    text = panel.to_csv(cols, rows)
    assert text.splitlines()[0].startswith("experiment_id,period_start") and not text.startswith("﻿")
