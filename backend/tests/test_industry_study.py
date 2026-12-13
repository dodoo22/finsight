"""Industry study: tie-preserving quintiles, Top X %, per-industry ranking, directions, common samples, settings."""

from datetime import date

import pytest

from app.lab import industry, metric_config, metric_rank, portfolio, research_industry, stats
from app.lab.selection import SelectionRule, cut_count, select
from tests.helpers import make_dataset


# ------------------------------------------------------------------ statistics
def test_quintiles_keep_ties_together_and_q1_is_lowest():
    rows = [{"code": f"{i:04d}", "v": v} for i, v in enumerate([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])]
    q = stats.quantile_groups(rows, "v", 5)
    assert q["actual"] == 5 and [len(q["groups"][g]) for g in range(1, 6)] == [2, 2, 2, 2, 2]
    assert [r["v"] for r in q["groups"][1]] == [1, 2]                       # Q1 = lowest raw values
    # discrete scores: identical values never split, fewer groups allowed
    disc = [{"code": f"{i:04d}", "v": v} for i, v in enumerate([0] * 6 + [1] * 2 + [2] * 2)]
    d = stats.quantile_groups(disc, "v", 5)
    groups = {g: {r["v"] for r in rs} for g, rs in d["groups"].items()}
    assert all(len(vs) == 1 for vs in groups.values())                       # one value per group
    assert sum(len(rs) for rs in d["groups"].values()) == 10
    assert d["actual"] < 5 and d["note"]
    # each value lives in exactly one group
    seen = {}
    for g, rs in d["groups"].items():
        for r in rs:
            assert seen.setdefault(r["v"], g) == g


def test_quintiles_refuse_small_samples_and_skip_missing():
    rows = [{"code": "a", "v": 1}, {"code": "b", "v": None}, {"code": "c", "v": 3}]
    q = stats.quantile_groups(rows, "v", 5)
    assert q["actual"] == 0 and q["n"] == 2 and "少於" in q["note"]


def test_terciles_unchanged_for_old_experiments():
    # documented limitation: terciles split by sort order, ties can be split (kept as is for reproducibility)
    rows = [{"code": c, "score": 50} for c in ("a", "b", "c")]
    t = stats.terciles(rows, "score")
    assert [len(t[k]) for k in ("high", "mid", "low")] == [1, 1, 1]


def test_bh_adjust_known_values():
    q = stats.bh_adjust([0.01, 0.04, None, 0.03, 0.2])
    assert q[2] is None
    # m = 4: raw p·m/rank = 0.04, 0.06, 0.0533, 0.2 → monotone from the largest rank down
    assert q[0] == pytest.approx(0.04) and q[3] == pytest.approx(0.0533333, rel=1e-4)
    assert q[1] == pytest.approx(0.0533333, rel=1e-4)
    assert q[4] == pytest.approx(0.2)


# ------------------------------------------------------------------ Top X %
def test_top_pct_rounds_up_and_never_exceeds_pool():
    r = SelectionRule("top_pct", top_pct=20)
    assert [cut_count(n, r) for n in (0, 1, 4, 5, 6, 10, 11, 88)] == [0, 1, 1, 1, 2, 2, 3, 18]
    assert cut_count(3, SelectionRule("top_pct", top_pct=100)) == 3
    assert cut_count(3, SelectionRule("top_n", top_n=10)) == 3


def test_top_pct_is_applied_by_rules_piotroski_and_metric_alike():
    rule = SelectionRule("top_pct", top_pct=40)
    rules_rows = [{"code": f"{i}", "classification": "partial", "score": s, "conditions": {}}
                  for i, s in enumerate([90, 80, 70, 60, 50])]
    assert [r["code"] for r in select(rules_rows, rule)] == ["0", "1"]          # ⌈0.4 × 5⌉ = 2
    pio = [{"code": f"{i}", "classification": "fail", "f_score": f} for i, f in enumerate([9, 7, 5, 3, 1])]
    assert [r["code"] for r in select(pio, rule, baseline=True)] == ["0", "1"]
    met = [{"code": f"{i}", "metric_value": v} for i, v in enumerate([5.0, 4.0, 3.0, 2.0, 1.0])]
    assert len(metric_rank.select_top(met, None, rule)) == 2
    # unchanged default behaviour for the existing top-N path
    assert len(metric_rank.select_top(met, None)) == 5


def test_default_direction_is_none_when_undefined_and_old_keys_still_parse():
    assert metric_rank.default_direction("capex_to_revenue") == "none"         # registry: higher_is_better None
    eff = metric_config.effective(overrides={})
    assert metric_rank.default_direction("debt_ratio", eff) == "none"
    assert metric_rank.parse("metric:debt_ratio:asc") == ("debt_ratio", "asc")  # stored experiment keys still valid


# ------------------------------------------------------------------ indicator settings
def test_research_defaults_follow_the_candidate_table():
    d = metric_config.defaults()
    want = {"roe": "desc", "roa": "desc", "roic": "desc", "gross_margin": "desc", "operating_margin": "desc",
            "revenue_growth": "desc", "fcf_margin": "desc", "ocf_margin": "desc", "pe": "asc", "pb": "asc",
            "inventory_turnover": "desc", "fixed_asset_turnover": "desc", "cash_conversion_cycle": "asc",
            "debt_ratio": "none", "current_ratio": "none", "rd_ratio": "none", "capex_to_revenue": "none"}
    assert {k: d[k]["direction"] for k in want} == want
    assert d["rd_ratio"]["data_status"] == "unsupported"
    for v in d.values():
        for ref in v["references"]:
            assert ref in metric_config.SOURCES
    eff = metric_config.effective(overrides={})
    assert not eff["debt_ratio"]["rankable"] and eff["roe"]["rankable"] and not eff["rd_ratio"]["rankable"]


def test_override_validation():
    assert metric_config.validate_override("debt_ratio", "range", [20, 60]) == {"direction": "range", "range": [20.0, 60.0]}
    with pytest.raises(ValueError):
        metric_config.validate_override("debt_ratio", "range", [60, 20])
    with pytest.raises(ValueError):
        metric_config.validate_override("debt_ratio", "range", None)
    with pytest.raises(ValueError):
        metric_config.validate_override("rd_ratio", "desc", None)
    eff = metric_config.effective(overrides={"debt_ratio": {"direction": "asc", "range": None}})
    assert eff["debt_ratio"]["direction"] == "asc" and eff["debt_ratio"]["custom"]
    assert metric_config.defaults()["debt_ratio"]["direction"] == "none"       # defaults untouched


# ------------------------------------------------------------------ classification
SNAP = {"source": "test", "url": "u", "retrieved": "2026-12-13", "nodes": {
    "D100": {"title": "IC設計", "subchains": [{"node": "D110", "title": "x", "companies": [
        {"code": "1001", "name": "台積電設計"}, {"code": "1003", "name": "both"}, {"code": "1006", "name": "elsewhere"}]}]},
    "D300": {"title": "IC/晶圓製造", "subchains": [{"node": "D310", "title": "晶圓製造", "companies": [
        {"code": "1002", "name": "設計公司"}, {"code": "1003", "name": "both"}]}]},
    "D900": {"title": "IC封裝測試", "companies": [{"code": "1004", "name": "晶圓製造"}]}}}


def test_classification_is_exclusive_and_never_uses_names():
    rows = research_industry.classify([("1001", "台積電設計", "半導體業"), ("1002", "設計公司", "半導體業"),
                                       ("1003", "both", "半導體業"), ("1004", "晶圓製造", "半導體業"),
                                       ("1005", "IC設計", "半導體業"), ("1006", "elsewhere", "電子零組件業"),
                                       ("1007", "食品", "食品工業"), ("1008", "other", "塑膠工業")], SNAP)
    by = {r["code"]: r for r in rows}
    assert by["1001"]["research_industry"] == "ic_design"                     # the name says nothing
    assert by["1002"]["research_industry"] == "semi_mfg"
    assert by["1003"]["status"] == "unclassified" and by["1003"]["research_industry"] is None
    assert by["1004"]["research_industry"] == "semi_pkg"                      # packaging is not manufacturing
    assert by["1005"]["status"] == "unclassified"                             # not listed on the platform
    # listed on an IC node but not 半導體業: follows the official category, the platform listing is noted
    assert by["1006"]["research_industry"] == "tw:電子零組件業" and "IC設計" in by["1006"]["note"]
    assert by["1007"]["research_industry"] == "food"
    assert by["1008"]["research_industry"] == "tw:塑膠工業"
    keys = [r["research_industry"] for r in rows if r["status"] == "classified"]
    assert len(keys) == len({r["code"] for r in rows if r["status"] == "classified"})   # one group per company


def test_research_industry_keys():
    assert research_industry.is_key("semi_mfg") and research_industry.is_key("tw:鋼鐵工業")
    assert not research_industry.is_key("tw:") and not research_industry.is_key("鋼鐵工業")
    assert research_industry.info("tw:鋼鐵工業")["name"] == "鋼鐵工業"
    assert "綜合類別" in research_industry.info("tw:其他")["definition"]
    assert research_industry.official_key("食品工業") == "food"             # v1 key kept


# ------------------------------------------------------------------ the study
def _company(industry_name, gm, debt, pe_eps=1.0):
    annual = {}
    for y in (2020, 2021, 2022, 2023):
        annual[y] = {"revenue": 100.0, "gross_profit": gm, "cost_of_revenue": 100.0 - gm, "total_assets": 100.0,
                     "total_liabilities": debt, "equity": 100.0 - debt, "net_income": 10.0, "eps": pe_eps,
                     "close_price": 20.0, "operating_income": 5.0}
    return {"industry": industry_name, "annual": annual}


@pytest.fixture
def study(monkeypatch):
    from app.lab import market
    monkeypatch.setattr(market, "prices", lambda code: ())
    monkeypatch.setattr(market, "dividends", lambda code: None)
    monkeypatch.setattr(market, "benchmark", lambda: ((), "測試：無大盤"))
    ret = {}
    monkeypatch.setattr(portfolio, "stock_return",
                        lambda code, s, e, d=True: {"return_pct": ret.get(code), "flags": [],
                                                    "reason": None if ret.get(code) is not None else "無股價"})
    monkeypatch.setattr(portfolio, "simulate", lambda w, *a, **k: {"positions": [], "nav": [], "total_return_pct": 1.0,
                                                                   "invested_count": len(w), "excluded_count": 0})
    spec = {}
    # industry A: high gross margins 60..69; industry B: low margins 10..19 → rankings must be per industry
    for i in range(10):
        spec[f"A{i}"] = _company("半導體業", 60.0 + i, 20.0 + i)
        spec[f"B{i}"] = _company("食品工業", 10.0 + i, 30.0 + i)
        ret[f"A{i}"] = float(i)
        ret[f"B{i}"] = float(i)
    spec["B9"]["annual"][2022]["gross_profit"] = None      # missing → not evaluable, never 0
    ret["B8"] = None                                        # only the return target loses B8
    ds = make_dataset(spec, [2020, 2021, 2022, 2023])
    codes = {"semi_mfg": [f"A{i}" for i in range(10)], "food": [f"B{i}" for i in range(10)]}
    items = {"metric:gross_margin": industry.Item("metric:gross_margin", "毛利率", "metric", metric="gross_margin",
                                                  direction="desc"),
             "metric:debt_ratio": industry.Item("metric:debt_ratio", "負債比率", "metric", metric="debt_ratio",
                                                direction="none"),
             "metric:pe_asc": industry.Item("metric:pe_asc", "負債比率（低）", "metric", metric="debt_ratio",
                                            direction="asc"),
             "metric:range": industry.Item("metric:range", "負債比率區間", "metric", metric="debt_ratio",
                                           direction="range", range=[22.0, 24.0]),
             "metric:rd_ratio": industry.Item("metric:rd_ratio", "研發費用率", "metric", metric=None,
                                              data_status="unsupported", unsupported_reason="資料尚未支援")}
    per = {k: list(items) for k in codes}
    p = industry.StudyParams(industries=["semi_mfg", "food"], codes=codes, periods=[(date(2023, 7, 1), date(2024, 6, 30))],
                             items=items, per_industry=per, selection=SelectionRule("top_pct", top_pct=20),
                             common_sample=False)
    return industry.run(ds, p), p


def test_industries_are_ranked_separately(study):
    r, _ = study
    cols = r["panel"]["columns"]
    rows = [dict(zip(cols, x)) for x in r["panel"]["rows"] if x[cols.index("item_key")] == "metric:gross_margin"]
    top_b = max((x for x in rows if x["research_industry"] == "food" and x["value"] is not None), key=lambda x: x["value"])
    assert top_b["industry_pct_rank"] == 100.0 and top_b["quintile"] is None   # 9 valid < 10 → no quintile
    top_a = max((x for x in rows if x["research_industry"] == "semi_mfg"), key=lambda x: x["value"])
    assert top_a["industry_pct_rank"] == 100.0 and top_a["quintile"] == "Q5"
    per = r["periods"][0]["industries"]
    sel_a = per["semi_mfg"]["items"]["metric:gross_margin"]["portfolio"]["codes"]
    sel_b = per["food"]["items"]["metric:gross_margin"]["portfolio"]["codes"]
    assert sel_a == ["A9", "A8"] and sel_b == ["B8", "B7"]                     # ⌈20% × pool⌉ within each industry


def test_missing_is_excluded_not_zero(study):
    r, _ = study
    food = r["periods"][0]["industries"]["food"]["items"]["metric:gross_margin"]
    assert food["n_valid"] == 9 and food["coverage"] == 0.9
    assert any("營業毛利" in m["reason"] or "毛利" in m["reason"] for m in food["missing_reasons"])
    cols = r["panel"]["columns"]
    b9 = [dict(zip(cols, x)) for x in r["panel"]["rows"] if x[cols.index("code")] == "B9"
          and x[cols.index("item_key")] == "metric:gross_margin"][0]
    assert b9["value"] is None and b9["evaluable"] is False and b9["exclusion_reason"]


def test_direction_none_and_unsupported_do_not_select(study):
    r, _ = study
    it = r["periods"][0]["industries"]["semi_mfg"]["items"]
    assert it["metric:debt_ratio"]["portfolio"]["status"] == "no_selection_rule"
    assert it["metric:debt_ratio"]["own"]["roe_next"]["rho_directed"] is None
    assert it["metric:rd_ratio"]["portfolio"]["status"] == "unsupported" and it["metric:rd_ratio"]["n_valid"] == 0
    assert it["metric:pe_asc"]["portfolio"]["codes"] == ["A0", "A1"]          # asc → lowest first
    rng = it["metric:range"]["portfolio"]
    assert rng["codes"] == ["A2", "A3", "A4"] and rng["target"] is None       # everything in [22, 24]
    # directed ρ flips sign for asc
    own_asc, own_none = it["metric:pe_asc"]["own"]["return_pct"], it["metric:debt_ratio"]["own"]["return_pct"]
    assert own_asc["rho"] == own_none["rho"] and own_asc["rho_directed"] == -own_none["rho"]


def test_common_sample_is_per_target(study):
    r, _ = study
    cs = r["periods"][0]["industries"]["food"]["common_sample"]
    # B9 has no gross margin → not in any common sample; B8 has no return → only the return sample loses it
    assert cs["base"] == 9 and cs["roe_next"] == 9 and cs["return_pct"] == 8
    assert "metric:rd_ratio" not in cs["items"]                                # unsupported items do not empty it


def test_bh_q_values_attached(study):
    r, _ = study
    assert r["tests"] > 0
    st = r["periods"][0]["industries"]["semi_mfg"]["items"]["metric:gross_margin"]["own"]["return_pct"]
    assert st["p_value"] is not None and st["q_value"] >= st["p_value"]
