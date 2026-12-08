"""Compare several strategies (and the Piotroski baseline) under one identical experimental setting."""

from __future__ import annotations

from app.indicators.dataset import Dataset
from app.lab import stats
from app.lab.backtest import LIMITATIONS, BacktestParams, run_period
from app.lab.selection import SNAPSHOT_METRICS


def run(full: Dataset, strategies: list[dict], p: BacktestParams, min_selected: int = 5, progress=None, check=None) -> dict:
    """strategies: [{key, name, definition (StrategyDefinition) | 'piotroski', version?}]"""
    out = []
    for k, s in enumerate(strategies):
        if check:
            check()
        if progress:
            progress(f"策略 {k + 1}/{len(strategies)}：{s['name']}", k, len(strategies))
        try:
            r = run_period(full, s["definition"], p, with_population=False)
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
            "settings_note": "所有策略使用相同的資料集、選股日、觀察期間、初始資金、配置方式與交易成本設定。"}
