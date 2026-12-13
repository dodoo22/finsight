"""研究腳本 scripts/research/mixed_score.py：平均名次百分位、缺值處理、同分精確相等，以及與既有選股函式的銜接。"""
import sys
from pathlib import Path

import pytest
from scipy.stats import rankdata

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "research"))

from mixed_score import MissingComponent, avg_rank_pct, mixed_scores

from app.lab import industry


def test_avg_rank_pct_matches_pandas_average_pct():
    vals = {"A": 3.0, "B": 1.0, "C": 3.0, "D": -2.0, "E": 3.0, "F": 0.0}
    got = avg_rank_pct(vals)
    codes = list(vals)
    want = rankdata([vals[c] for c in codes], method="average") / len(codes)  # = pandas rank(method="average", pct=True)
    assert [float(got[c]) for c in codes] == pytest.approx(list(want), abs=1e-15)
    assert got["A"] == got["C"] == got["E"]  # ties share the average rank
    assert float(got["D"]) == pytest.approx(1 / 6)


def test_mixed_score_is_weighted_sum_of_percentiles_within_pool():
    a = {"1": 10.0, "2": 20.0, "3": 30.0, "4": 40.0, "X": 999.0}   # X is outside the pool
    b = {"1": 4.0, "2": 3.0, "3": 2.0, "4": 1.0, "X": -999.0}
    score, pct = mixed_scores({"a": a, "b": b}, {"a": 0.5, "b": 0.5}, {"1", "2", "3", "4"})
    assert set(score) == {"1", "2", "3", "4"}                    # only the fixed pool is scored
    assert pct["a"] == {"1": 0.25, "2": 0.5, "3": 0.75, "4": 1.0}  # X does not shift the ranks
    assert all(v == 0.625 for v in score.values())               # 0.5·k/4 + 0.5·(5−k)/4


def test_missing_component_stops_instead_of_filling():
    a = {"1": 1.0, "2": None, "3": 3.0}
    b = {"1": 1.0, "2": 2.0, "3": 3.0}
    with pytest.raises(MissingComponent):
        mixed_scores({"a": a, "b": b}, {"a": 0.5, "b": 0.5}, {"1", "2", "3"})
    # a company outside the pool may be missing: it is simply not scored
    score, _ = mixed_scores({"a": a, "b": b}, {"a": 0.5, "b": 0.5}, {"1", "3"})
    assert set(score) == {"1", "3"}


def test_equal_scores_are_exactly_equal_and_ties_follow_stock_code():
    # 0.5·(1/3) + 0.5·(3/3) and 0.5·(2/3) + 0.5·(2/3) are equal; with floats they could differ by rounding
    a = {"3008": 1.0, "2454": 2.0, "1101": 3.0}
    b = {"3008": 3.0, "2454": 2.0, "1101": 1.0}
    score, _ = mixed_scores({"a": a, "b": b}, {"a": 0.5, "b": 0.5}, set(a))
    assert score["3008"] == score["2454"] == score["1101"]
    it = industry.Item("mixed:T", "T", "metric", direction="desc", selection={"mode": "top_n", "top_n": 2},
                       selection_default={"mode": "top_n", "top_n": 2})
    # future returns in the pool rows must not influence the order
    pool = [{"code": c, "value": v, "return_pct": r} for (c, v), r in zip(score.items(), (90.0, -50.0, 10.0))]
    chosen, info = industry._select(it, pool, None)
    assert [r["code"] for r in chosen] == ["1101", "2454"]
    assert info["ties"]["tied"] == 3 and info["ties"]["included"] == 2
