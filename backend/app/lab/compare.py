"""Compare several strategies (and the Piotroski baseline) under one identical experimental setting."""

from __future__ import annotations

from app.indicators.dataset import Dataset
from app.lab import stats
from app.lab.backtest import LIMITATIONS, BacktestParams, evaluable, run_period, score_rows, strategy_kind
from app.lab.selection import SNAPSHOT_METRICS


def _pop_summary(pop: dict) -> dict:
    """Score/rank vs later outcomes, per strategy: Spearman and the next-year ROE / return by tercile."""
    return {"n": pop.get("n"), "definition": pop.get("definition"), "next_fiscal_year": pop.get("next_fiscal_year"),
            "candidates": pop.get("candidates"), "n_roe_next": pop.get("n_roe_next"),
            "no_price": len(pop.get("excluded") or []), "ranking_note": pop.get("ranking_note"),
            "spearman_return": pop.get("spearman_return"), "spearman_roe_next": pop.get("spearman_roe_next"),
            "groups": [{"group": g["group"], "label": g["label"], "n": g["n"], "value_range": g.get("value_range"),
                        "return_median": g["return"]["median"], "roe_next_median": g["roe_next"]["median"],
                        "roe_next_n": g["roe_next"]["n"]} for g in pop.get("groups", [])]}


def _sample(r: dict, definition, restrict) -> dict:
    """Sample sizes at each stage, so differences between strategies can be traced (nothing is changed here)."""
    kind = strategy_kind(definition)
    cc = r["classification_counts"]
    if kind == "rules":
        passed, label = cc.get("full", 0) + cc.get("partial", 0), "通過硬性條件"
    elif kind == "piotroski":
        passed, label = r["universe_size"] - cc.get("insufficient", 0), "九項訊號齊全（無硬性條件）"
    else:
        passed, label = (r.get("metric_rank") or {}).get("ranked"), "指標有值（無硬性條件）"
    pop = r.get("population") or {}
    return {"common": len(restrict) if restrict is not None else None, "universe": r["universe_size"],
            "hard_fail": cc.get("fail", 0) if kind == "rules" else None,
            "insufficient": cc.get("insufficient", 0),
            "eligible": passed, "eligible_label": label, "population": pop.get("candidates"),
            "with_return": pop.get("n"), "with_roe_next": pop.get("n_roe_next")}


def common_sample(full: Dataset, strategies: list[dict], p: BacktestParams) -> tuple[dict, dict, set[str]]:
    """Score every strategy once; the common valid sample = companies every strategy can evaluate."""
    scored, ev = {}, {}
    for s in strategies:
        try:
            scored[s["key"]] = score_rows(full, s["definition"], p)
        except ValueError:
            continue
        kind = strategy_kind(s["definition"])
        ev[s["key"]] = {r["code"] for r in scored[s["key"]][1] if evaluable(r, kind, p.selection)}
    universe = set().union(*({r["code"] for r in v[1]} for v in scored.values())) if scored else set()
    common = set.intersection(*ev.values()) if ev else set()
    names = {r["code"]: r["name"] for v in scored.values() for r in v[1]}
    left_out = []
    for c in sorted(universe - common):
        by = [s["name"] for s in strategies if s["key"] in ev and c not in ev[s["key"]]]
        left_out.append({"code": c, "name": names.get(c, c), "not_evaluable_by": by})
    info = {"enabled": True, "universe": len(universe), "common": len(common), "excluded": len(universe) - len(common),
            "per_strategy": [{"key": s["key"], "name": s["name"], "evaluable": len(ev.get(s["key"], ())),
                              "not_evaluable": len(universe) - len(ev.get(s["key"], ()))} for s in strategies],
            "excluded_companies": left_out[:300],
            "note": "只使用每個待比較策略都能評估的企業：規則策略需有分數且不是「資料不足待確認」"
                    "（勾選「僅納入所有條件皆可評估」時還需全部條件可評估）；Piotroski 需九項訊號齊全；"
                    "單一指標排名需該指標有值。選股、績效與相關分析都只在這個共同樣本內進行。"}
    return info, scored, common


def run(full: Dataset, strategies: list[dict], p: BacktestParams, min_selected: int = 5, progress=None, check=None,
        common_only: bool = False) -> dict:
    """strategies: [{key, name, definition (StrategyDefinition) | 'piotroski' | 'metric:…', version?}]"""
    out = []
    cs_info, scored, restrict = (common_sample(full, strategies, p) if common_only else (None, {}, None))
    returns: dict = {}  # per-company returns are identical across strategies: compute once
    for k, s in enumerate(strategies):
        if check:
            check()
        if progress:
            progress(f"策略 {k + 1}/{len(strategies)}：{s['name']}", k, len(strategies))
        try:
            r = run_period(full, s["definition"], p, with_population=True, scored=scored.get(s["key"]),
                           restrict=restrict, return_cache=returns)
        except ValueError as e:
            out.append({"key": s["key"], "name": s["name"], "error": str(e)})
            continue
        sel = r["selected"]
        chars = {m: stats.describe([x["metrics"].get(m) for x in sel]) for m in SNAPSHOT_METRICS}
        out.append({"key": s["key"], "name": s["name"], "version": s.get("version"), "error": None,
                    "selection_rule": r["selection_rule"], "selected_count": len(sel),
                    "insufficient": len(sel) < min_selected,
                    "codes": [x["code"] for x in sel], "names": {x["code"]: x["name"] for x in sel},
                    "industry_distribution": r["industry_distribution"], "characteristics": chars,
                    "portfolio": r["portfolio"], "followup": r["followup"], "pit": r["pit"],
                    "universe_size": r["universe_size"], "classification_counts": r["classification_counts"],
                    "completeness": {k2: v2 for k2, v2 in r["completeness"].items() if k2 != "companies"},
                    "population": _pop_summary(r.get("population") or {}),
                    "sample": _sample(r, s["definition"], restrict),
                    "cutoff_ties": r.get("cutoff_ties"),
                    "metric_rank": {k2: v2 for k2, v2 in r["metric_rank"].items() if k2 != "missing_companies"}
                    if r.get("metric_rank") else None,
                    "positions": [{"code": x["code"], "name": x["name"], "score": x["score"],
                                   "return_pct": x["position"].get("return_pct"), "excluded": x["position"].get("excluded")}
                                  for x in sel],
                    "benchmark": r["benchmark"]})
    ok = [x for x in out if not x["error"]]
    sets = {x["key"]: set(x["codes"]) for x in ok}
    keys = list(sets)
    matrix = [[stats.jaccard(sets[a], sets[b]) for b in keys] for a in keys]
    common = set.intersection(*sets.values()) if sets else set()
    unique = {a: sorted(sets[a] - set().union(*(sets[b] for b in keys if b != a))) for a in keys}
    names = {}
    for x in ok:
        names.update(x["names"])
    bench = ok[0]["benchmark"] if ok else {"available": False, "reason": "沒有可比較的策略"}
    for x in ok:
        x.pop("benchmark", None)
    return {"strategies": out, "keys": keys, "jaccard": matrix, "common": sorted(common), "unique": unique,
            "names": names, "benchmark": bench, "min_selected": min_selected, "limitations": LIMITATIONS,
            "common_sample": cs_info or {"enabled": False},
            "settings_note": "所有策略使用相同的資料集、選股日、觀察期間、初始資金、配置方式與交易成本設定。"}
