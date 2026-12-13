"""Scoring and selection shared by every research experiment (strategies and the Piotroski baseline)."""

from __future__ import annotations

import math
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
    mode: str = "full"            # full | pass | score | top_n | top_pct
    threshold: float | None = None
    top_n: int | None = None
    piotroski_min: int = 8        # baseline: F-Score >= this (all nine signals available)
    require_complete: bool = False  # only companies whose every condition is evaluable (no missing)
    top_pct: float | None = None  # top_pct mode: the best X % of the eligible pool (see cut_count)

    def describe(self) -> str:
        base = {"full": "完全符合所有條件", "pass": "通過全部硬性條件（完全符合＋部分符合）",
                "score": f"通過硬性條件且評分 ≥ {self.threshold:g}" if self.threshold is not None else "評分門檻",
                "top_n": f"通過硬性條件且評分排名前 {self.top_n} 名",
                "top_pct": f"通過硬性條件且評分排名前 {self.top_pct:g}%（{PCT_RULE}）" if self.top_pct else "前 X%",
                }.get(self.mode, self.mode)
        return base + ("；僅納入所有條件皆可評估的企業" if self.require_complete else "")


PCT_RULE = "家數＝⌈X% × 可評估母體家數⌉，母體有企業時至少 1 家"


def cut_count(pool_size: int, rule: SelectionRule, default_n: int = 10) -> int:
    """How many to take from a ranked pool of `pool_size` (top_n / top_pct; never more than the pool)."""
    if pool_size <= 0:
        return 0
    if rule.mode == "top_pct":
        pct = rule.top_pct if rule.top_pct is not None else 20.0
        return min(pool_size, max(1, math.ceil(pct / 100 * pool_size - 1e-9)))
    return min(pool_size, max(1, rule.top_n or default_n))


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
                   engine: RuleEngine | None = None, codes=None) -> list[dict]:
    """codes: optional subset of companies to score (industry benchmarks still use every peer in the dataset)."""
    engine = engine or RuleEngine(ds, definition)
    base = engine.universe() if codes is None else [c for c in engine.universe() if c in codes]
    codes = universe_filter(ds, base, industries, markets)
    rows = []
    for c in codes:
        r = evaluate_company(engine, c)
        rows.append({"code": c, "name": r["name"], "industry": r["industry"], "market": r["market"],
                     "classification": r["classification"], "hard_status": r["hard_status"], "score": r["score"],
                     "score_coverage": r["score_coverage"], "passed": r["passed"], "failed": r["failed"],
                     "missing": r["missing"], "total": r["total"],
                     "conditions": {l["id"]: {"status": l["status"], "satisfaction": l["satisfaction"],
                                              **({"label": l["label"], **_missing_reason(l)} if l["status"] == "missing" else {})}
                                    for l in r["conditions"]},
                     "metrics": _snapshot(ds, c)})
    rows.sort(key=sort_key)
    for k, r in enumerate(rows, start=1):
        r["rank"] = k
    return rows


def _missing_reason(leaf: dict) -> dict:
    side = leaf["right"] if (leaf["left"].get("value") is not None and leaf.get("right")) else leaf["left"]
    return {"reason": side.get("reason") or "資料不足", "reason_code": side.get("reason_code") or "missing_input"}


REASON_GROUP = {"not_applicable": "沒有適用年度（無法評估）", "insufficient_history": "歷史資料期數不足",
                "insufficient_peers": "同業樣本不足", "invalid_denominator": "分母 ≤ 0，比率不具意義"}


def is_complete(row: dict) -> bool:
    """Every condition evaluable (pass or fail). Missing is never turned into 0 — such rows are left out instead."""
    return all(c["status"] != "missing" for c in row.get("conditions", {}).values())


def completeness_report(rows: list[dict], rule: SelectionRule, baseline: bool = False, limit: int = 300) -> dict:
    """How many companies the 'all conditions evaluable' option leaves out, and why."""
    if baseline:
        return {"enabled": False, "applicable": False}
    excluded = [r for r in rows if not is_complete(r)]
    by_cond: dict[str, dict] = {}
    by_reason: dict[str, int] = {}
    companies = []
    for r in excluded:
        miss = [(cid, c) for cid, c in r["conditions"].items() if c["status"] == "missing"]
        for cid, c in miss:
            e = by_cond.setdefault(cid, {"id": cid, "label": c.get("label") or cid, "count": 0})
            e["count"] += 1
            key = REASON_GROUP.get(c.get("reason_code") or "", "財報資料缺漏")
            by_reason[key] = by_reason.get(key, 0) + 1
        companies.append({"code": r["code"], "name": r["name"], "missing_count": len(miss),
                          "missing": [{"id": cid, "label": c.get("label") or cid, "reason": c.get("reason")} for cid, c in miss]})
    companies.sort(key=lambda x: (-x["missing_count"], x["code"]))
    return {"enabled": rule.require_complete, "applicable": True, "universe": len(rows),
            "complete": len(rows) - len(excluded), "excluded": len(excluded),
            "by_condition": sorted(by_cond.values(), key=lambda e: (-e["count"], e["id"])),
            "by_reason": [{"reason": k, "count": v} for k, v in sorted(by_reason.items(), key=lambda kv: -kv[1])],
            "companies": companies[:limit]}


def score_piotroski(ds: Dataset, industries=None, markets=None, min_f: int = 8, codes=None) -> list[dict]:
    base = sorted(ds.companies) if codes is None else sorted(c for c in codes if c in ds.companies)
    codes = universe_filter(ds, base, industries, markets)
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


def piotroski_order(r: dict):
    return (-r["f_score"], r["code"])


def piotroski_rule_text(rule: SelectionRule) -> str:
    if rule.mode == "top_n":
        return (f"Piotroski F-Score 前 {max(1, rule.top_n or 10)} 名（九項訊號皆有資料；F 由高至低，"
                "同分依股票代號由小到大）")
    if rule.mode == "top_pct":
        return (f"Piotroski F-Score 前 {rule.top_pct or 20:g}%（九項訊號皆有資料的母體；{PCT_RULE}；F 由高至低，"
                "同分依股票代號由小到大）")
    return f"Piotroski F-Score ≥ {rule.piotroski_min}（門檻模式：九項訊號皆有資料且達門檻者全部納入）"


def select(rows: list[dict], rule: SelectionRule, baseline: bool = False) -> list[dict]:
    if baseline:
        # Piotroski baseline (nine signals available). Two explicit modes:
        #   top_n      → F-Score high → low, ties by stock code ascending (fixed, never by later outcomes), first N
        #   otherwise  → threshold: every company with F >= piotroski_min
        if rule.mode in ("top_n", "top_pct"):
            ranked = sorted([r for r in rows if r["classification"] != "insufficient"], key=piotroski_order)
            return ranked[: cut_count(len(ranked), rule)]
        return [r for r in rows if r["classification"] == "full"]
    if rule.require_complete:
        rows = [r for r in rows if is_complete(r)]
    hard_pass = [r for r in rows if r["classification"] in ("full", "partial")]
    if rule.mode == "full":
        return [r for r in rows if r["classification"] == "full"]
    if rule.mode == "pass":
        return hard_pass
    if rule.mode == "score":
        t = rule.threshold if rule.threshold is not None else 0
        return [r for r in hard_pass if r["score"] is not None and r["score"] >= t]
    if rule.mode in ("top_n", "top_pct"):
        ranked = sorted([r for r in hard_pass if r["score"] is not None], key=lambda r: (-r["score"], r["code"]))
        return ranked[: cut_count(len(ranked), rule)]
    raise ValueError(f"未知的入選方式：{rule.mode}")
