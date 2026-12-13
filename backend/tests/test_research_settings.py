"""Per-item research settings (selection specs), comparison modes A / B, generic condition analysis."""

from datetime import date

import pytest

from app.lab import industry, metric_config, portfolio
from app.rules.schema import StrategyDefinition
from tests.helpers import cmp, make_dataset, strategy


# ------------------------------------------------------------------ specs
def test_defaults_are_per_item_and_labelled_by_origin():
    eff = metric_config.effective(overrides={})
    assert eff["roic"]["selection"] == {**eff["roic"]["selection"], "mode": "top_pct", "top_pct": 20.0, "origin": "system"}
    assert eff["pe"]["direction"] == "asc" and eff["pe"]["selection"]["mode"] == "top_pct"
    for k in ("capex_to_revenue", "rd_ratio", "debt_ratio"):
        assert eff[k]["direction"] == "none" and eff[k]["selection"]["mode"] == "none"
    f = metric_config.item_setting({}, "piotroski", "piotroski")["selection"]
    assert f["mode"] == "threshold" and f["threshold"] == 8 and f["origin"] == "literature"
    r = metric_config.item_setting({}, "strategy:1", "rules")["selection"]
    assert r["mode"] == "full" and r["origin"] == "strategy"
    assert "非最佳化" in metric_config.ORIGINS["system"]


def test_legal_modes_depend_on_item_type():
    assert metric_config.legal_modes("piotroski") == ["threshold", "top_n", "top_pct", "none"]
    assert "full" in metric_config.legal_modes("rules") and "pass" in metric_config.legal_modes("rules")
    assert metric_config.legal_modes("metric", "none") == ["range", "none"]             # nothing can be ranked
    assert metric_config.legal_modes("metric", "desc", "unsupported") == ["none"]
    with pytest.raises(ValueError):
        metric_config.validate_selection("metric", "none", {"mode": "top_n", "top_n": 10})
    with pytest.raises(ValueError):
        metric_config.validate_selection("piotroski", "desc", {"mode": "threshold", "threshold": 12})
    with pytest.raises(ValueError):
        metric_config.validate_selection("metric", "desc", {"mode": "range", "range": [5, 1]})
    ok = metric_config.validate_selection("rules", "desc", {"mode": "threshold", "threshold": 70, "require_complete": True})
    assert ok["threshold"] == 70.0 and ok["require_complete"] is True and ok["origin"] == "user"


def test_unified_override_keeps_required_conditions_and_refuses_unrankable_items():
    u = {"mode": "top_n", "top_n": 5}
    spec, note = metric_config.unified_override("piotroski", "desc", {"mode": "threshold", "threshold": 8}, u)
    assert spec == {"mode": "top_n", "top_n": 5, "origin": "experiment"} and note
    spec, _ = metric_config.unified_override("rules", "desc", {"mode": "full", "require_complete": True}, u)
    assert spec["mode"] == "top_n" and spec["require_complete"] is True               # required conditions kept
    assert metric_config.unified_override("metric", "none", {"mode": "none"}, u)[0] is None
    spec, note = metric_config.unified_override("metric", "none", {"mode": "range", "range": [1, 2]}, u)
    assert spec is None and "排序" in note                                             # range without an order
    spec, _ = metric_config.unified_override("metric", "asc", {"mode": "range", "range": [1, 2]}, u)
    assert spec["range"] == [1, 2] and spec["mode"] == "top_n"                          # range kept, ranked inside
    assert metric_config.unified_override("rules", "desc", {"mode": "none"}, u)[0] is None


def test_select_threshold_top_and_full():
    pool = [{"code": f"{i:04d}", "value": v, "classification": "full" if v >= 8 else "partial"}
            for i, v in enumerate([9, 8, 8, 7, 5, 3])]
    f = industry.Item("piotroski", "F", "piotroski", selection={"mode": "threshold", "threshold": 8})
    assert [r["code"] for r in industry._select(f, pool, None)[0]] == ["0000", "0001", "0002"]
    top = industry.Item("m", "m", "metric", metric="roic", direction="desc", selection={"mode": "top_pct", "top_pct": 20})
    chosen, info = industry._select(top, pool, None)
    assert [r["code"] for r in chosen] == ["0000", "0001"] and info["target"] == 2       # ⌈20% × 6⌉
    asc = industry.Item("m", "m", "metric", metric="pe", direction="asc", selection={"mode": "threshold", "threshold": 5})
    assert [r["code"] for r in industry._select(asc, pool, None)[0]] == ["0005", "0004"]  # low first, ≤ 5
    full = industry.Item("s1", "s", "rules", selection={"mode": "full"})
    assert len(industry._select(full, pool, None)[0]) == 3


# ------------------------------------------------------------------ the engine with per-item specs
def _company(industry_name, gm, debt):
    return {"industry": industry_name, "annual": {y: {
        "revenue": 100.0, "gross_profit": gm, "cost_of_revenue": 100.0 - gm, "total_assets": 100.0,
        "total_liabilities": debt, "equity": 100.0 - debt, "net_income": 10.0, "eps": 1.0, "close_price": 20.0,
        "operating_income": 5.0} for y in (2020, 2021, 2022, 2023)}}


@pytest.fixture
def ds(monkeypatch):
    from app.lab import market
    monkeypatch.setattr(market, "prices", lambda code: ())
    monkeypatch.setattr(market, "dividends", lambda code: None)
    monkeypatch.setattr(market, "benchmark", lambda: ((), "測試：無大盤"))
    monkeypatch.setattr(portfolio, "stock_return", lambda code, s, e, d=True: {"return_pct": float(int(code[1:])),
                                                                                "flags": [], "reason": None})
    monkeypatch.setattr(portfolio, "simulate", lambda w, *a, **k: {"positions": [], "nav": [], "total_return_pct": 1.0,
                                                                   "invested_count": len(w), "excluded_count": 0})
    return make_dataset({f"X{i}": _company("鋼鐵工業", 20.0 + i, 20.0 + 3 * i) for i in range(20)}, [2020, 2021, 2022, 2023])


DEFN = StrategyDefinition.model_validate(strategy(
    cmp("gm", "gross_margin", ">=", 25, type_="hard"), cmp("dr", "debt_ratio", "<=", 60, type_="soft"),
    cmp("gm2", "gross_margin", ">=", 35, type_="soft")))


def _items(unified=None):
    """A rule strategy that is not A–E, a threshold metric, a Top 20 % metric and a direction-less metric."""
    specs = {
        "s99": industry.Item("s99", "通用測試策略", "rules", DEFN, strategy_id=99, version=1),
        "metric:gross_margin": industry.Item("metric:gross_margin", "毛利率", "metric", metric="gross_margin",
                                             direction="desc"),
        "metric:roe": industry.Item("metric:roe", "ROE", "metric", metric="roe", direction="desc"),
        "metric:debt_ratio": industry.Item("metric:debt_ratio", "負債比率", "metric", metric="debt_ratio",
                                           direction="none"),
    }
    defaults = {"s99": {"mode": "pass"}, "metric:gross_margin": {"mode": "threshold", "threshold": 35},
                "metric:roe": {"mode": "top_pct", "top_pct": 20}, "metric:debt_ratio": {"mode": "none"}}
    for k, it in specs.items():
        it.selection_default = defaults[k]
        if unified:
            it.selection, it.override_note = metric_config.unified_override(it.kind, it.direction, defaults[k], unified)
        else:
            it.selection = defaults[k] if defaults[k]["mode"] != "none" else None
    return specs


def _run(ds, unified=None, common=False, cond="s99"):
    items = _items(unified)
    codes = {"tw:鋼鐵工業": [f"X{i}" for i in range(20)]}
    p = industry.StudyParams(industries=["tw:鋼鐵工業"], codes=codes, periods=[(date(2023, 7, 1), date(2024, 6, 30))],
                             items=items, per_industry={"tw:鋼鐵工業": list(items)}, unified=unified,
                             common_sample=common, conditions_item=cond)
    return industry.run(ds, p)


def test_mode_a_each_item_uses_its_own_rule(ds):
    r = _run(ds)
    it = r["periods"][0]["industries"]["tw:鋼鐵工業"]["items"]
    assert it["s99"]["portfolio"]["selected"] == 15                    # hard pass: gross margin ≥ 25 → X5..X19
    assert it["metric:gross_margin"]["portfolio"]["selected"] == 5      # threshold ≥ 35 → X15..X19
    assert it["metric:roe"]["portfolio"]["selected"] == 4               # ⌈20% × 20⌉
    dr = it["metric:debt_ratio"]
    assert dr["portfolio"]["status"] == "no_selection_rule" and dr["quintiles"]["actual"] == 5   # stats still run
    assert dr["own"]["return_pct"]["rho"] is not None and dr["own"]["return_pct"]["rho_directed"] is None
    pub = r["items"]["metric:gross_margin"]
    assert pub["selection_default"]["mode"] == "threshold" and not pub["overridden"]


def test_mode_b_unifies_counts_without_touching_defaults(ds):
    u = {"mode": "top_n", "top_n": 3}
    r = _run(ds, unified=u, common=True)
    it = r["periods"][0]["industries"]["tw:鋼鐵工業"]["items"]
    for k in ("s99", "metric:gross_margin", "metric:roe"):
        assert it[k]["portfolio"]["selected"] == 3, k
    assert it["metric:debt_ratio"]["portfolio"]["status"] == "no_selection_rule"
    assert "不選股" in it["metric:debt_ratio"]["portfolio"]["reason"]
    pub = r["items"]["metric:gross_margin"]
    assert pub["overridden"] and pub["selection_default"] == {"mode": "threshold", "threshold": 35}
    assert pub["selection"]["mode"] == "top_n"


def test_common_pool_is_evaluable_not_passing(ds):
    """A strict item (threshold) must not shrink the pool of the others: the common pool only needs evaluability."""
    r = _run(ds, common=True)
    ind = r["periods"][0]["industries"]["tw:鋼鐵工業"]
    assert ind["portfolio_common"]["pool"] == 20
    assert ind["items"]["metric:roe"]["portfolio"]["pool"] == 20


def test_condition_analysis_works_for_any_rule_strategy(ds):
    r = _run(ds)
    c = r["periods"][0]["industries"]["tw:鋼鐵工業"]["conditions"]
    assert c["name"] == "通用測試策略" and {x["id"] for x in c["conditions"]} == {"gm", "dr", "gm2"}
    soft = {x["id"]: x for x in c["conditions"]}["dr"]
    assert soft["without"]["return_pct"]["rho_full"] is not None


def test_panel_records_the_rule_used(ds):
    r = _run(ds, unified={"mode": "top_pct", "top_pct": 10})
    cols = r["panel"]["columns"]
    assert "selection_rule" in cols
    rows = [dict(zip(cols, x)) for x in r["panel"]["rows"]]
    assert {x["selection_rule"] for x in rows if x["item_key"] == "metric:debt_ratio"} == {None}
    assert all("前 10%" in x["selection_rule"] for x in rows if x["item_key"] == "metric:roe")


def test_requested_mix_fscore_threshold_roic_top20_custom_top10_capex_stats_only(ds):
    """The acceptance case: four items in one study, each with a different rule, then unified Top N."""
    # Piotroski F >= 8 on a pool of F-Scores (synthetic financials here have no cash-flow data for F-Score)
    pio = industry.Item("piotroski", "Piotroski", "piotroski", direction="desc",
                        selection={"mode": "threshold", "threshold": 8})
    pool = [{"code": f"P{i}", "value": f} for i, f in enumerate([9, 8, 8, 7, 5, 3])]
    assert [r["code"] for r in industry._select(pio, pool, None)[0]] == ["P0", "P1", "P2"]

    defaults = {"s99": {"mode": "top_n", "top_n": 10}, "metric:roic": {"mode": "top_pct", "top_pct": 20},
                "metric:capex_to_revenue": {"mode": "none"}}

    def items(unified=None):
        out = {"s99": industry.Item("s99", "自訂策略", "rules", DEFN, strategy_id=99, version=1),
               "metric:roic": industry.Item("metric:roic", "ROIC", "metric", metric="roe", direction="desc"),
               "metric:capex_to_revenue": industry.Item("metric:capex_to_revenue", "資本支出／營收", "metric",
                                                        metric="debt_ratio", direction="none")}
        for k, it in out.items():
            it.selection_default = dict(defaults[k])
            if unified:
                it.selection, it.override_note = metric_config.unified_override(it.kind, it.direction,
                                                                                defaults[k], unified)
            else:
                it.selection = dict(defaults[k]) if defaults[k]["mode"] != "none" else None
        return out

    def run(unified=None):
        its = items(unified)
        p = industry.StudyParams(industries=["tw:鋼鐵工業"], codes={"tw:鋼鐵工業": [f"X{i}" for i in range(20)]},
                                 periods=[(date(2023, 7, 1), date(2024, 6, 30))], items=its,
                                 per_industry={"tw:鋼鐵工業": list(its)}, unified=unified)
        return industry.run(ds, p)

    a = run()
    it = a["periods"][0]["industries"]["tw:鋼鐵工業"]["items"]
    assert it["s99"]["portfolio"]["pool"] == 15 and it["s99"]["portfolio"]["selected"] == 10   # pass hard, Top 10
    assert it["metric:roic"]["portfolio"]["selected"] == 4                                     # ⌈20% × 20⌉
    cap = it["metric:capex_to_revenue"]
    assert cap["portfolio"]["status"] == "no_selection_rule" and cap["quintiles"]["actual"] == 5
    assert cap["own"]["return_pct"]["rho"] is not None
    assert not any(a["items"][k]["overridden"] for k in defaults)

    b = run({"mode": "top_n", "top_n": 5})
    it = b["periods"][0]["industries"]["tw:鋼鐵工業"]["items"]
    assert it["s99"]["portfolio"]["selected"] == 5 and it["metric:roic"]["portfolio"]["selected"] == 5
    assert it["s99"]["portfolio"]["pool"] == 15                     # hard conditions still apply under the override
    assert it["metric:capex_to_revenue"]["portfolio"]["status"] == "no_selection_rule"
    assert b["items"]["s99"]["overridden"] and b["items"]["metric:roic"]["overridden"]
    assert b["items"]["s99"]["selection_default"] == {"mode": "top_n", "top_n": 10}            # default untouched
    assert defaults["metric:roic"] == {"mode": "top_pct", "top_pct": 20}
