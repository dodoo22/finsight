"""Historical strategy validation: score on what was known at the selection date, then follow what happened.

One *period* = (selection date, end of observation). Batch validation runs several periods with the same
settings. Returns use real cached closes and dividend records (app.lab.portfolio); later financial performance
uses the statements that became available by the end of the observation period.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.indicators.dataset import Dataset
from app.lab import market, portfolio, stats
from app.lab.pit import DEADLINE_NOTE, available_on, pit_dataset, pit_summary
from app.lab.selection import (PIOTROSKI_ID, SelectionRule, completeness_report, is_complete, score_piotroski,
                               score_strategy, select)
from app.rules.schema import StrategyDefinition

FOLLOW_METRICS = [("roa", "ROA", "percent"), ("roe", "ROE", "percent"),
                  ("operating_cash_flow", "營業現金流", "twd_k"), ("net_income", "稅後淨利", "twd_k")]
SCORE_BINS = [(0, 20), (20, 40), (40, 60), (60, 80), (80, 100.0001)]
LIMITATIONS = [
    DEADLINE_NOTE,
    "存活者偏誤：企業清單來自 FinMind 目前的上市櫃公司資料，已下市企業不在樣本中，歷史報酬可能被高估。",
    "股價為未還原收盤價；現金股利於除息日入帳（不再投入），股票股利於除權日增加股數。股票分割、減資、"
    "現金增資未處理，偵測到疑似情況時會逐筆標示。",
    "交易以收盤價成交；手續費 0.1425%（最低 20 元，未計折讓）、證交稅 0.3%。",
    "財務評分只用選股日已可取得的財報；後續財務表現則使用觀察期結束前已可取得的年報。",
]


@dataclass
class BacktestParams:
    as_of: date
    end: date
    capital: float = 1_000_000
    allocation: str = "equal"          # equal | score
    include_fees: bool = True
    include_dividends: bool = True
    rf_pct: float = 1.5
    industries: list[str] = field(default_factory=list)
    markets: list[str] = field(default_factory=list)
    fy_start: int | None = None
    fy_end: int | None = None
    selection: SelectionRule = field(default_factory=SelectionRule)
    population: str = "hard_pass"      # hard_pass | all_scored : companies used for score-vs-return statistics


def _weights(sel: list[dict], allocation: str) -> dict[str, float]:
    if allocation == "score":
        w = {r["code"]: max(r["score"] or 0, 0) for r in sel}
        if sum(w.values()) > 0:
            return w
    return {r["code"]: 1.0 for r in sel}


def followup(full: Dataset, codes: list[str], base_fy: str, end: date) -> dict:
    """Financial performance in the fiscal years after `base_fy` whose annual reports were out by `end`."""
    labels = full.periods["annual"]
    if base_fy not in labels:
        return {"years": [], "companies": {}, "summary": {}}
    b = labels.index(base_fy)
    years = [k for k in range(b + 1, len(labels)) if available_on(int(labels[k]), 0) <= end]
    out = {}
    for c in codes:
        if c not in full.companies:
            continue
        per = {}
        for k in [b] + years:
            per[labels[k]] = {m: full.point(c, m, "annual", k).value for m, _, _ in FOLLOW_METRICS}
        out[c] = per
    summary = {}
    for k in [b] + years:
        lbl = labels[k]
        summary[lbl] = {m: stats.describe([out[c][lbl][m] for c in out]) for m, _, _ in FOLLOW_METRICS}
    return {"base_year": base_fy, "years": [labels[k] for k in years], "companies": out, "summary": summary,
            "note": None if years else f"觀察期結束（{end.isoformat()}）前尚無 {base_fy} 之後的年報可用。"}


def run_period(full: Dataset, strategy: StrategyDefinition | str, p: BacktestParams, with_population: bool = True,
               progress=None) -> dict:
    if p.end <= p.as_of:
        raise ValueError("觀察期間結束日必須晚於選股日")
    pds = pit_dataset(full, p.as_of, p.fy_start, p.fy_end)
    baseline = strategy == PIOTROSKI_ID
    rows = (score_piotroski(pds, p.industries, p.markets, p.selection.piotroski_min) if baseline
            else score_strategy(pds, strategy, p.industries, p.markets))
    chosen = select(rows, p.selection, baseline)
    completeness = completeness_report(rows, p.selection, baseline)
    if progress:
        progress("計算投資組合")
    sim = portfolio.simulate(_weights(chosen, p.allocation), p.as_of, p.end, p.capital, p.include_fees,
                             p.include_dividends, p.rf_pct)
    pos = {x["code"]: x for x in sim["positions"]}
    base_fy = pds.periods["annual"][-1]
    fu = followup(full, [r["code"] for r in chosen], base_fy, p.end)
    selected = []
    for r in chosen:
        x = pos.get(r["code"], {})
        selected.append({**{k: r[k] for k in ("code", "name", "industry", "classification", "score", "rank")},
                         "f_score": r.get("f_score"), "metrics": r["metrics"], "position": x,
                         "followup": fu["companies"].get(r["code"])})
    bench_series, bench_reason = market.benchmark()
    bench = portfolio.index_series(bench_series, p.as_of, p.end, p.capital, p.rf_pct) if bench_series else \
        {"available": False, "reason": bench_reason}

    result = {
        "pit": pit_summary(pds, p.as_of), "period": {"start": p.as_of.isoformat(), "end": p.end.isoformat()},
        "universe_size": len(rows), "selected_count": len(chosen),
        "selection_rule": "Piotroski F-Score ≥ %d（九項訊號皆有資料）" % p.selection.piotroski_min if baseline
        else p.selection.describe(),
        "classification_counts": {k: sum(r["classification"] == k for r in rows)
                                  for k in ("full", "partial", "insufficient", "fail")},
        "completeness": completeness,
        "selected": selected, "portfolio": {k: v for k, v in sim.items() if k != "positions"},
        "benchmark": {**bench, "label": market.BENCHMARK_LABEL}, "followup": {k: v for k, v in fu.items() if k != "companies"},
        "ranking": [{k: r.get(k) for k in ("code", "name", "industry", "classification", "score", "rank", "f_score")}
                    for r in rows],
        "industry_distribution": _industries(chosen),
    }
    if not chosen:
        result["empty_reason"] = "此設定在選股日沒有任何企業符合入選條件；沒有補入其他公司。"
    if with_population:
        if progress:
            progress("計算全體樣本的後續報酬")
        pop_rows = [r for r in rows if is_complete(r)] if (p.selection.require_complete and not baseline) else rows
        result["population"] = population_analysis(full, pop_rows, p, base_fy)
    return result


def _industries(rows: list[dict]) -> list[dict]:
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["industry"]] = counts.get(r["industry"], 0) + 1
    return [{"industry": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def population_analysis(full: Dataset, rows: list[dict], p: BacktestParams, base_fy: str) -> dict:
    """Score vs later return / ROE for every scored company in the population (not only the selected ones)."""
    pop = [r for r in rows if r["score"] is not None and
           (p.population == "all_scored" or r["classification"] in ("full", "partial"))]
    labels = full.periods["annual"]
    next_fy = None
    if base_fy in labels:
        b = labels.index(base_fy)
        if b + 1 < len(labels) and available_on(int(labels[b + 1]), 0) <= p.end:
            next_fy = b + 1
    items = []
    excluded = []
    for r in pop:
        sr = portfolio.stock_return(r["code"], p.as_of, p.end, p.include_dividends)
        if sr["return_pct"] is None:
            excluded.append({"code": r["code"], "name": r["name"], "reason": sr["reason"]})
            continue
        roe_next = full.point(r["code"], "roe", "annual", next_fy).value if next_fy is not None else None
        items.append({"code": r["code"], "name": r["name"], "industry": r["industry"], "score": r["score"],
                      "return_pct": sr["return_pct"], "roe_next": roe_next, "flags": sr.get("flags", [])})
    ret_rho = stats.spearman([x["score"] for x in items], [x["return_pct"] for x in items])
    roe_rho = stats.spearman([x["score"] for x in items], [x["roe_next"] for x in items])
    groups = stats.terciles(items, "score")
    group_rows = []
    for name, label in (("high", "高分組"), ("mid", "中分組"), ("low", "低分組")):
        g = groups[name]
        group_rows.append({"group": name, "label": label, "n": len(g),
                           "score_range": [g[-1]["score"], g[0]["score"]] if g else None,
                           "return": stats.describe([x["return_pct"] for x in g]),
                           "roe_next": stats.describe([x["roe_next"] for x in g])})
    bins = []
    for lo, hi in SCORE_BINS:
        g = [x for x in items if lo <= x["score"] < hi]
        bins.append({"range": [lo, min(hi, 100)], "n": len(g), "return": stats.describe([x["return_pct"] for x in g]),
                     "roe_next": stats.describe([x["roe_next"] for x in g])})
    return {
        "definition": "通過硬性條件且有評分的企業" if p.population == "hard_pass" else "所有有評分的企業",
        "n": len(items), "excluded": excluded,
        "next_fiscal_year": labels[next_fy] if next_fy is not None else None,
        "spearman_return": ret_rho, "spearman_roe_next": roe_rho,
        "groups": group_rows, "bins": bins,
        "kruskal_return": stats.kruskal({g: [x["return_pct"] for x in groups[g]] for g in groups}),
        "high_vs_low_return": stats.mannwhitney([x["return_pct"] for x in groups["high"]],
                                                [x["return_pct"] for x in groups["low"]]),
        "scatter": [{"code": x["code"], "name": x["name"], "score": x["score"], "return_pct": x["return_pct"],
                     "roe_next": x["roe_next"]} for x in items],
        "flagged": [{"code": x["code"], "name": x["name"], "flags": x["flags"]} for x in items if x["flags"]],
    }


def run_batch(full: Dataset, strategy, periods: list[tuple[date, date]], base: BacktestParams, progress=None,
              check=None) -> dict:
    results = []
    for k, (s, e) in enumerate(periods):
        if check:
            check()
        if progress:
            progress(f"期間 {k + 1}/{len(periods)}：{s.isoformat()} → {e.isoformat()}", k, len(periods))
        p = BacktestParams(**{**base.__dict__, "as_of": s, "end": e})
        try:
            results.append({"ok": True, **run_period(full, strategy, p)})
        except ValueError as err:
            results.append({"ok": False, "period": {"start": s.isoformat(), "end": e.isoformat()}, "error": str(err)})
    summary = []
    for r in results:
        if not r["ok"]:
            summary.append({"start": r["period"]["start"], "end": r["period"]["end"], "error": r["error"]})
            continue
        pf, bm, pop = r["portfolio"], r["benchmark"], r.get("population", {})
        summary.append({"start": r["period"]["start"], "end": r["period"]["end"], "base_fy": r["pit"]["latest_annual"],
                        "selected": r["selected_count"], "invested": pf.get("invested_count"),
                        "total_return_pct": pf.get("total_return_pct"), "annualized_pct": pf.get("annualized_pct"),
                        "max_drawdown_pct": pf.get("max_drawdown_pct"), "volatility_pct": pf.get("volatility_pct"),
                        "sharpe": pf.get("sharpe"),
                        "benchmark_return_pct": bm.get("total_return_pct") if bm.get("available") else None,
                        "spearman_return": (pop.get("spearman_return") or {}).get("rho"),
                        "spearman_p": (pop.get("spearman_return") or {}).get("p_value"),
                        "population_n": pop.get("n")})
    ok = [s for s in summary if "error" not in s and s["total_return_pct"] is not None]
    return {"periods": results, "summary": summary, "limitations": LIMITATIONS,
            "aggregate": {"periods_ok": len(ok),
                          "total_return": stats.describe([s["total_return_pct"] for s in ok]),
                          "excess_vs_benchmark": stats.describe([s["total_return_pct"] - s["benchmark_return_pct"]
                                                                 for s in ok if s["benchmark_return_pct"] is not None]),
                          "spearman_return": stats.describe([s["spearman_return"] for s in ok])}}
