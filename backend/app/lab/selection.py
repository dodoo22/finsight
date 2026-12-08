"""Scoring and selection shared by every research experiment (strategies and the Piotroski baseline)."""

from __future__ import annotations

from dataclasses import dataclass

from app.indicators.dataset import Dataset
from app.lab import piotroski
from app.rules.engine import RuleEngine
from app.rules.schema import StrategyDefinition
from app.screening.ranking import evaluate_company, sort_key

PIOTROSKI_ID = "piotroski"
SNAPSHOT_METRICS = ["roe", "roa", "gross_margin", "operating_margin", "revenue_growth", "debt_ratio",
                    "current_ratio", "operating_cash_flow", "net_income", "pe", "pb", "dividend_yield"]


@dataclass
class SelectionRule:
    mode: str = "full"            # full | pass | score | top_n
    threshold: float | None = None
    top_n: int | None = None
    piotroski_min: int = 8        # baseline: F-Score >= this (all nine signals available)

    def describe(self) -> str:
        return {"full": "完全符合所有條件", "pass": "通過全部硬性條件（完全符合＋部分符合）",
                "score": f"通過硬性條件且評分 ≥ {self.threshold:g}" if self.threshold is not None else "評分門檻",
                "top_n": f"通過硬性條件且評分排名前 {self.top_n} 名"}.get(self.mode, self.mode)


def universe_filter(ds: Dataset, codes: list[str], industries: list[str] | None, markets: list[str] | None) -> list[str]:
    out = []
    for c in codes:
        co = ds.companies[c]
        if industries and co.industry not in industries:
            continue
        if markets and co.market not in markets:
            continue
        out.append(c)
    return out


def _snapshot(ds: Dataset, code: str) -> dict:
    i = ds.latest_index("annual")
    return {m: (None if (p := ds.point(code, m, "annual", i).value) is None else round(p, 4)) for m in SNAPSHOT_METRICS}


def score_strategy(ds: Dataset, definition: StrategyDefinition, industries=None, markets=None,
                   engine: RuleEngine | None = None) -> list[dict]:
    engine = engine or RuleEngine(ds, definition)
    codes = universe_filter(ds, engine.universe(), industries, markets)
    rows = []
    for c in codes:
        r = evaluate_company(engine, c)
        rows.append({"code": c, "name": r["name"], "industry": r["industry"], "market": r["market"],
                     "classification": r["classification"], "hard_status": r["hard_status"], "score": r["score"],
                     "score_coverage": r["score_coverage"], "passed": r["passed"], "failed": r["failed"],
                     "missing": r["missing"], "total": r["total"],
                     "conditions": {l["id"]: {"status": l["status"], "satisfaction": l["satisfaction"]}
                                    for l in r["conditions"]},
                     "metrics": _snapshot(ds, c)})
    rows.sort(key=sort_key)
    for k, r in enumerate(rows, start=1):
        r["rank"] = k
    return rows


def score_piotroski(ds: Dataset, industries=None, markets=None, min_f: int = 8) -> list[dict]:
    codes = universe_filter(ds, sorted(ds.companies), industries, markets)
    rows = []
    for c in codes:
        f = piotroski.fscore(ds, c)
        co = ds.companies[c]
        if not f["complete"]:
            cls = "insufficient"
        else:
            cls = "full" if f["f_score"] >= min_f else "fail"
        rows.append({"code": c, "name": co.name, "industry": co.industry, "market": co.market,
                     "classification": cls, "hard_status": "pass" if f["complete"] else "missing",
                     "score": round(f["f_score"] / 9 * 100, 2) if f["complete"] else None,
                     "f_score": f["f_score"] if f["complete"] else None, "signals_available": f["available"],
                     "signals": f["signals"], "score_coverage": f["available"] / 9,
                     "metrics": _snapshot(ds, c)})
    rows.sort(key=lambda r: ({"full": 0, "fail": 1, "insufficient": 2}[r["classification"]],
                             -(r["score"] if r["score"] is not None else -1), r["code"]))
    for k, r in enumerate(rows, start=1):
        r["rank"] = k
    return rows


def select(rows: list[dict], rule: SelectionRule, baseline: bool = False) -> list[dict]:
    if baseline:  # the Piotroski baseline always uses its own rule: F >= piotroski_min with nine signals
        return [r for r in rows if r["classification"] == "full"]
    hard_pass = [r for r in rows if r["classification"] in ("full", "partial")]
    if rule.mode == "full":
        return [r for r in rows if r["classification"] == "full"]
    if rule.mode == "pass":
        return hard_pass
    if rule.mode == "score":
        t = rule.threshold if rule.threshold is not None else 0
        return [r for r in hard_pass if r["score"] is not None and r["score"] >= t]
    if rule.mode == "top_n":
        ranked = sorted([r for r in hard_pass if r["score"] is not None], key=lambda r: (-r["score"], r["code"]))
        return ranked[: max(1, rule.top_n or 10)]
    raise ValueError(f"未知的入選方式：{rule.mode}")
