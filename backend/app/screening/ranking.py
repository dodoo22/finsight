"""Screening & Ranking Engine.

Classification (public):
    full          完全符合：硬性條件全部通過，且所有軟性條件皆有資料並達標
    partial       部分符合：硬性條件通過，但有軟性條件未達標或資料不足
    insufficient  資料不足待確認：硬性條件無一不通過，但至少一項因資料不足無法判斷
    fail          不符合：至少一項硬性條件（依 AND/OR/NOT 邏輯）未通過

Personalised score (0–100, public):
    有軟性條件時： score = 100 × Σ(wᵢ·sᵢ) ÷ Σ(wᵢ)，只計入「有資料」的軟性條件
        sᵢ = 1（達標）；未達標時 linear 模式 sᵢ = max(0, 1 − 差距 ÷ 容忍距離)，binary 模式 sᵢ = 0
        容忍距離 = 條件自訂 tolerance，否則 max(|門檻| × default_tolerance_ratio, 單位下限)
        趨勢條件 sᵢ = 符合次數 ÷ 檢查次數
    沒有軟性條件時： score = 100 × 通過的硬性條件數 ÷ 有資料的硬性條件數
    score_coverage = 有資料的權重 ÷ 全部權重 —— 覆蓋率低於 50% 時標記「評分可信度低」
Missing data is excluded from both numerator and denominator (never scored as 0).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.indicators.dataset import Dataset
from app.rules.engine import RuleEngine
from app.rules.schema import StrategyDefinition

CLASS_ORDER = {"full": 0, "partial": 1, "insufficient": 2, "fail": 3}
CLASS_LABEL = {"full": "完全符合", "partial": "部分符合", "insufficient": "資料不足待確認", "fail": "不符合"}
KEY_METRICS = ["roe", "revenue_growth", "gross_margin", "debt_ratio", "operating_cash_flow", "free_cash_flow",
               "pe", "dividend_yield"]


@dataclass
class RiskFlag:
    code: str
    level: str  # high | medium | info
    message: str
    metric: str
    period: str
    value: float | None

    def public(self) -> dict:
        return self.__dict__


def risk_flags(ds: Dataset, code: str) -> list[dict]:
    """Generic, strategy-independent financial risk reminders based on the latest annual data."""
    i = ds.latest_index("annual")
    lbl = ds.label_at("annual", i) or "?"
    flags: list[RiskFlag] = []

    def v(metric: str, idx: int = i):
        return ds.point(code, metric, "annual", idx).value

    ni = v("net_income")
    if ni is not None and ni < 0:
        flags.append(RiskFlag("net_loss", "high", f"{lbl} 年度稅後淨利為負（虧損）", "net_income", lbl, ni))
    fcf = v("free_cash_flow")
    if fcf is not None and fcf < 0:
        flags.append(RiskFlag("negative_fcf", "medium", f"{lbl} 年度自由現金流為負，需檢視資本支出與營運現金流", "free_cash_flow", lbl, fcf))
    ocf = v("operating_cash_flow")
    if ocf is not None and ocf < 0:
        flags.append(RiskFlag("negative_ocf", "high", f"{lbl} 年度營業活動現金流為負", "operating_cash_flow", lbl, ocf))
    dr = v("debt_ratio")
    if dr is not None and dr > 65:
        flags.append(RiskFlag("high_debt", "medium", f"負債比率 {dr:.1f}% 偏高（> 65%）", "debt_ratio", lbl, dr))
    cr = v("current_ratio")
    if cr is not None and cr < 1:
        flags.append(RiskFlag("low_liquidity", "medium", f"流動比率 {cr:.2f} 倍低於 1，短期償債壓力較大", "current_ratio", lbl, cr))
    ic = v("interest_coverage")
    if ic is not None and ic < 3:
        flags.append(RiskFlag("low_interest_coverage", "medium", f"利息保障倍數 {ic:.1f} 倍偏低（< 3）", "interest_coverage", lbl, ic))
    q = v("ocf_to_net_income")
    if q is not None and q < 0.5:
        flags.append(RiskFlag("low_earnings_quality", "medium", f"營業現金流僅為淨利的 {q:.2f} 倍，盈餘轉換為現金的能力偏弱", "ocf_to_net_income", lbl, q))
    nor = v("non_operating_ratio")
    if nor is not None and nor > 50:
        flags.append(RiskFlag("non_operating_dependence", "high", f"業外損益占稅前淨利 {nor:.0f}%，獲利主要來自本業以外", "non_operating_ratio", lbl, nor))
    g1, g2 = v("revenue_growth"), v("revenue_growth", i - 1)
    if g1 is not None and g2 is not None and g1 < 0 and g2 < 0:
        flags.append(RiskFlag("revenue_decline", "medium", "營收連續兩年衰退", "revenue_growth", lbl, g1))
    gm, gm_prev = v("gross_margin"), v("gross_margin", i - 2)
    if gm is not None and gm_prev is not None and gm_prev - gm > 5:
        flags.append(RiskFlag("margin_compression", "info", f"毛利率兩年內下滑 {gm_prev - gm:.1f} 個百分點", "gross_margin", lbl, gm))
    if ds.row(code, "annual", i) is None:
        flags.append(RiskFlag("missing_latest", "info", f"尚無 {lbl} 年度財報資料", "—", lbl, None))
    return [f.public() for f in flags]


def key_metrics(ds: Dataset, code: str) -> dict:
    i = ds.latest_index("annual")
    out = {}
    for m in KEY_METRICS:
        p = ds.point(code, m, "annual", i)
        out[m] = None if p.value is None else round(p.value, 4)
    return out


def evaluate_company(engine: RuleEngine, code: str) -> dict:
    ds = engine.ds
    c = ds.companies[code]
    leaves = [engine.evaluate_leaf(cond, code) for cond in engine.conditions]
    hard = [l for l in leaves if l.type == "hard"]
    soft = [l for l in leaves if l.type == "soft"]
    hard_status = engine.hard_status(code)

    if hard_status == "fail":
        cls = "fail"
    elif hard_status == "missing":
        cls = "insufficient"
    elif all(l.status == "pass" for l in soft):
        cls = "full"
    else:
        cls = "partial"

    if soft:
        w_total = sum(l.weight for l in soft)
        scored = [l for l in soft if l.satisfaction is not None and l.status != "missing"]
        w_eval = sum(l.weight for l in scored)
        score = (100 * sum(l.weight * l.satisfaction for l in scored) / w_eval) if w_eval > 0 else None
        coverage = (w_eval / w_total) if w_total > 0 else 1.0
        score_basis = "soft_weighted"
    else:
        evaluated = [l for l in hard if l.status != "missing"]
        score = (100 * sum(l.status == "pass" for l in evaluated) / len(evaluated)) if evaluated else None
        coverage = (len(evaluated) / len(hard)) if hard else 1.0
        score_basis = "hard_pass_ratio"

    evaluated_all = [l for l in leaves if l.status != "missing"]
    passed = sum(l.status == "pass" for l in leaves)
    failed = sum(l.status == "fail" for l in leaves)
    missing = sum(l.status == "missing" for l in leaves)

    return {
        "code": code,
        "name": c.name,
        "industry": c.industry,
        "market": c.market,
        "is_simulated": c.is_simulated,
        "classification": cls,
        "classification_label": CLASS_LABEL[cls],
        "hard_status": hard_status,
        "score": None if score is None else round(score, 2),
        "score_basis": score_basis,
        "score_coverage": round(coverage, 4),
        "low_confidence": coverage < 0.5,
        "passed": passed,
        "failed": failed,
        "missing": missing,
        "total": len(leaves),
        "match_ratio": round(passed / len(evaluated_all), 4) if evaluated_all else None,
        "conditions": [l.public() for l in leaves],
        "key_metrics": key_metrics(ds, code),
        "risk_flags": risk_flags(ds, code),
    }


def sort_key(r: dict):
    return (CLASS_ORDER[r["classification"]], -(r["score"] if r["score"] is not None else -1), r["code"])


def screen(ds: Dataset, definition: StrategyDefinition, engine: RuleEngine | None = None) -> dict:
    engine = engine or RuleEngine(ds, definition)
    codes = engine.universe()
    results = sorted((evaluate_company(engine, c) for c in codes), key=sort_key)
    for rank, r in enumerate(results, start=1):
        r["rank"] = rank
    counts = {k: 0 for k in CLASS_ORDER}
    for r in results:
        counts[r["classification"]] += 1
    cond_stats = []
    for cond in engine.conditions:
        st = {"pass": 0, "fail": 0, "missing": 0}
        for c in codes:
            st[engine.evaluate_leaf(cond, c).status] += 1
        cond_stats.append({"id": cond.id, "label": engine.default_label(cond), "type": cond.type, **st})
    return {
        "universe_size": len(codes),
        "counts": counts,
        "condition_stats": cond_stats,
        "results": results,
        "dataset": ds.summary(),
    }
