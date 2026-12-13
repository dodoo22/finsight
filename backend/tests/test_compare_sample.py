"""Piotroski top-N vs threshold selection, the fixed tie rule, and the sample-size breakdown of comparisons."""

import random

from app.lab.backtest import cutoff_ties, population_analysis
from app.lab.selection import SelectionRule, piotroski_rule_text, select


def _p(code, f):
    if f is None:
        return {"code": code, "classification": "insufficient", "f_score": None, "score": None}
    return {"code": code, "classification": "full" if f >= 8 else "fail", "f_score": f, "score": round(f / 9 * 100, 2)}


ROWS = [_p("2330", 9), _p("1101", 9), _p("2454", 8), _p("1216", 8), _p("2002", 7), _p("1301", 3), _p("9999", None)]


def test_piotroski_threshold_and_top_n_are_distinct_modes():
    thr = select(ROWS, SelectionRule("full", piotroski_min=8), baseline=True)
    assert {r["code"] for r in thr} == {"2330", "1101", "2454", "1216"}            # unchanged threshold mode
    top = select(ROWS, SelectionRule("top_n", top_n=3, piotroski_min=8), baseline=True)
    assert [r["code"] for r in top] == ["1101", "2330", "1216"]                     # F desc, then code asc
    top6 = select(ROWS, SelectionRule("top_n", top_n=6, piotroski_min=8), baseline=True)
    assert "2002" in {r["code"] for r in top6} and "9999" not in {r["code"] for r in top6}  # below threshold allowed; missing never
    assert "前 3 名" in piotroski_rule_text(SelectionRule("top_n", top_n=3))
    assert "門檻模式" in piotroski_rule_text(SelectionRule("full", piotroski_min=8))


def test_tie_rule_is_fixed_and_independent_of_input_order():
    rule = SelectionRule("top_n", top_n=3)
    expected = [r["code"] for r in select(ROWS, rule, baseline=True)]
    for seed in range(20):
        rows = ROWS[:]
        random.Random(seed).shuffle(rows)
        assert [r["code"] for r in select(rows, rule, baseline=True)] == expected


def test_cutoff_ties_report():
    rule = SelectionRule("top_n", top_n=3)
    chosen = select(ROWS, rule, baseline=True)
    t = cutoff_ties(ROWS, chosen, "piotroski", rule)
    assert (t["value"], t["tied"], t["included"], t["left_out"]) == (8, 2, 1, ["2454"])
    assert cutoff_ties(ROWS, chosen, "piotroski", SelectionRule("full")) is None    # threshold mode has no cut


def test_piotroski_population_is_all_complete_companies_not_only_above_threshold(monkeypatch):
    from datetime import date

    from app.lab import backtest, portfolio
    monkeypatch.setattr(portfolio, "stock_return", lambda code, s, e, d=True: {"return_pct": 1.0, "flags": []})

    class Full:
        periods = {"annual": ["2022"]}

    rows = [{**r, "name": r["code"], "industry": "x"} for r in ROWS]
    p = backtest.BacktestParams(as_of=date(2023, 7, 1), end=date(2024, 6, 30))
    pop = population_analysis(Full(), rows, p, "2022", kind="piotroski")
    assert pop["candidates"] == 6 and pop["n"] == 6                                  # F 3 and 7 included, missing not
    rules_rows = [{**r, "classification": "fail" if r["code"] == "1301" else r["classification"]} for r in rows]
    pop_rules = population_analysis(Full(), rules_rows, p, "2022", kind="rules")
    assert pop_rules["candidates"] == 4                                              # hard-fail companies stay out
