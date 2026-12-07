from __future__ import annotations

import json
import time
from datetime import date

import httpx
import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import dataset_dep, parse_definition, session_dep
from app.backtest.pnl import PnlError, simulate
from app.config import get_settings
from app.data import finmind
from app.explain.explainer import explain_result
from app.indicators.dataset import Dataset
from app.indicators.registry import METRICS
from app.llm.provider import LLMError
from app.llm.summary import company_summary, compare_summary
from app.models import Strategy, WatchlistItem
from app.rules.engine import RuleEngine
from app.screening.ranking import evaluate_company, key_metrics, risk_flags

router = APIRouter(prefix="/api", tags=["companies"])

RADAR_METRICS = ["roe", "gross_margin", "revenue_growth", "current_ratio", "debt_ratio", "ocf_to_net_income"]
COMPARE_TABLE_METRICS = ["revenue", "net_income", "eps", "revenue_growth", "net_income_growth", "gross_margin",
                         "operating_margin", "net_margin", "roe", "roa", "roic", "debt_ratio", "equity_multiplier",
                         "current_ratio", "quick_ratio", "interest_coverage", "operating_cash_flow", "free_cash_flow",
                         "ocf_to_net_income", "non_operating_ratio", "asset_turnover", "pe", "pb", "dividend_yield"]
HISTORY_METRICS = ["revenue", "gross_profit", "operating_income", "net_income", "eps", "gross_margin",
                   "operating_margin", "net_margin", "roe", "roa", "roic", "revenue_growth", "net_income_growth",
                   "total_assets", "total_liabilities", "equity", "debt_ratio", "current_ratio", "quick_ratio",
                   "equity_multiplier", "interest_coverage", "operating_cash_flow", "investing_cash_flow",
                   "financing_cash_flow", "capex", "free_cash_flow", "ocf_to_net_income", "non_operating_ratio",
                   "pe", "pb", "dividend_yield", "close_price", "asset_turnover", "cash", "inventory",
                   "accounts_receivable", "current_assets", "current_liabilities"]


def _r(v):
    return None if v is None else round(float(v), 4)


def percentile_rank(values: list[float], v: float, higher_is_better: bool | None) -> float:
    arr = np.array(values)
    pr = float((arr < v).sum() + 0.5 * (arr == v).sum()) / len(arr) * 100
    return 100 - pr if higher_is_better is False else pr


def industry_position(ds: Dataset, code: str, metrics: list[str]) -> list[dict]:
    c = ds.companies[code]
    i = ds.latest_index("annual")
    out = []
    for m in metrics:
        md = METRICS[m]
        mine = ds.point(code, m, "annual", i)
        peer_vals = [(pc, ds.point(pc, m, "annual", i).value) for pc in ds.peers(c.industry)]
        vals = [v for _, v in peer_vals if v is not None]
        mkt = [ds.point(pc, m, "annual", i).value for pc in ds.companies]
        mkt = [v for v in mkt if v is not None]
        out.append({
            "metric": m, "name": md.name, "unit": md.unit, "higher_is_better": md.higher_is_better,
            "value": _r(mine.value), "missing_reason": mine.reason,
            "industry_median": _r(np.median(vals)) if len(vals) >= 3 else None,
            "industry_mean": _r(np.mean(vals)) if len(vals) >= 3 else None,
            "market_median": _r(np.median(mkt)) if len(mkt) >= 5 else None,
            "industry_rank_pct": _r(percentile_rank(vals, mine.value, md.higher_is_better))
            if (mine.value is not None and len(vals) >= 3) else None,
            "peer_count": len(vals),
        })
    return out


@router.get("/companies")
def list_companies(q: str = "", industry: str = "", market: str = "",
                   ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    watch = set(session.scalars(select(WatchlistItem.code)).all())
    out = []
    ql = q.strip().lower()
    for code, c in sorted(ds.companies.items()):
        if ql and ql not in code.lower() and ql not in c.name.lower():
            continue
        if industry and c.industry != industry:
            continue
        if market and c.market != market:
            continue
        flags = risk_flags(ds, code)
        out.append({**c.info(), "key_metrics": key_metrics(ds, code), "risk_count": len(flags),
                    "high_risk_count": sum(f["level"] == "high" for f in flags), "watchlisted": code in watch})
    return {"companies": out, "dataset": ds.summary()}


def _series(ds: Dataset, code: str, freq: str, metrics: list[str]) -> dict:
    c = ds.companies[code]
    labels = ds.periods[freq]
    data = {}
    for m in metrics:
        if m not in c.metrics[freq]:
            continue
        pts = c.metrics[freq][m]
        data[m] = [{"period": labels[k], "value": _r(p.value), "reason": p.reason} for k, p in enumerate(pts)]
    return {"periods": labels, "metrics": data}


@router.get("/companies/{code}")
def company_detail(code: str, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    c = ds.companies.get(code)
    if c is None:
        raise HTTPException(404, "找不到公司")
    flags = risk_flags(ds, code)
    rows = []
    for k, r in enumerate(c.rows["annual"]):
        if not r.get("_absent"):
            rows.append({"period": r["label"], "period_end": r["period_end"], "announce_date": r["announce_date"],
                         "data_source": r["data_source"], "is_simulated": r["is_simulated"]})
    peers = []
    i = ds.latest_index("annual")
    for pc in ds.peers(c.industry):
        peers.append({"code": pc, "name": ds.companies[pc].name,
                      **{m: _r(ds.point(pc, m, "annual", i).value) for m in
                         ("revenue", "revenue_growth", "gross_margin", "roe", "debt_ratio", "pe", "dividend_yield")}})
    return {
        "company": c.info(),
        "watchlisted": session.get(WatchlistItem, code) is not None,
        "annual": _series(ds, code, "annual", HISTORY_METRICS),
        "quarterly": _series(ds, code, "quarterly", [m for m in HISTORY_METRICS if m != "dividend_yield"]),
        "reports": rows,
        "risk_flags": flags,
        "key_metrics": key_metrics(ds, code),
        "industry_position": industry_position(ds, code, COMPARE_TABLE_METRICS),
        "radar": industry_position(ds, code, RADAR_METRICS),
        "peers": peers,
        "latest_annual": ds.label_at("annual", i),
    }


MARKET_DATASETS = ("TaiwanStockPrice", "TaiwanStockDividend")
REFRESH_AFTER = 3 * 3600  # seconds: re-fetch a company's prices when the cached copy is older than this


def _refresh_market(code: str) -> None:
    """Re-fetch one company's daily closes and dividends when the cache is old. Best effort: on quota or
    network errors the cached copy stays in use (callers show the date of the last close they used)."""
    token = get_settings().finmind_token
    paths = [finmind.CACHE_DIR / f"{d}_{code}_{finmind.START_DATE}.json" for d in MARKET_DATASETS]
    if all(p.exists() and time.time() - p.stat().st_mtime < REFRESH_AFTER for p in paths):
        return
    client = finmind.FinMindClient(token=token, log=lambda *_: None)
    for d, path in zip(MARKET_DATASETS, paths):
        try:
            rows = client._fetch(d, code, finmind.START_DATE)
        except (finmind.FinMindError, httpx.HTTPError):  # QuotaExceeded is a FinMindError
            return
        old = json.loads(path.read_text()) if path.exists() else []
        if rows and len(rows) >= len(old):  # never replace a good copy with an empty or shorter answer
            path.write_text(json.dumps(rows, ensure_ascii=False))
        else:
            path.touch()  # checked just now; try again after REFRESH_AFTER


def _market_rows(code: str, fresh: bool = False) -> tuple[list[dict], list[dict]]:
    """Daily closes and dividend records for one company: the import's cache, fetched once if missing.
    `fresh`: first bring the cache up to date (paper trading needs today's close)."""
    if fresh:
        _refresh_market(code)
    client = finmind.FinMindClient(token=get_settings().finmind_token)
    try:
        return (client.get("TaiwanStockPrice", code, finmind.START_DATE),
                client.get("TaiwanStockDividend", code, finmind.START_DATE))
    except finmind.QuotaExceeded:
        raise HTTPException(503, "FinMind 每小時請求額度已用完（背景匯入正在使用），請稍後再試。")
    except (finmind.FinMindError, httpx.HTTPError) as e:
        raise HTTPException(502, f"無法取得股價資料：{e}")


@router.get("/companies/{code}/pnl")
def company_pnl(code: str, buy: date, sell: date | None = None, amount: float | None = None,
                shares: int | None = None, fees: bool = True, dividends: bool = True,
                ds: Dataset = Depends(dataset_dep)):
    """Historical what-if: buy on `buy`, sell on `sell` (default: latest close). Real prices only."""
    c = ds.companies.get(code)
    if c is None:
        raise HTTPException(404, "找不到公司")
    if ds.source != finmind.SOURCE:
        raise HTTPException(409, "預估損益需要真實股價。目前使用模擬資料，請到「設定 → 資料來源」切換為 FinMind 真實資料。")
    prices, divs = _market_rows(code)
    par_known = not c.name.endswith("*")
    try:
        result = simulate(prices, divs, buy, sell, amount=amount, shares=shares,
                          include_fees=fees, include_dividends=dividends)
    except PnlError as e:
        raise HTTPException(422, str(e))
    if not par_known and any(e["type"] == "stock" for e in result["dividends"]["events"]):
        result["notes"].append("此公司每股面額不是 10 元，股票股利配股數以面額 10 元估算，可能有誤差。")
    return {"company": {"code": c.code, "name": c.name, "industry": c.industry, "market": c.market},
            "data_source": "FinMind 真實股價（未還原收盤價）", "is_simulated": False, **result}


class EvalBody(BaseModel):
    definition: dict | None = None
    strategy_id: int | None = None


def _definition_from(body: EvalBody, session: Session) -> tuple[dict, dict]:
    if body.definition is not None:
        return body.definition, {"name": "目前編輯中的策略", "id": None, "version": None}
    if body.strategy_id is not None:
        s = session.get(Strategy, body.strategy_id)
        if s is None:
            raise HTTPException(404, "找不到策略")
        return s.definition, {"name": s.name, "id": s.id, "version": s.version}
    raise HTTPException(400, "需要 definition 或 strategy_id")


@router.post("/companies/{code}/evaluation")
def company_evaluation(code: str, body: EvalBody, ds: Dataset = Depends(dataset_dep),
                       session: Session = Depends(session_dep)):
    if code not in ds.companies:
        raise HTTPException(404, "找不到公司")
    raw, meta = _definition_from(body, session)
    d, validation = parse_definition(raw, ds)
    engine = RuleEngine(ds, d)
    result = evaluate_company(engine, code)
    in_universe = code in engine.universe()
    return {"strategy": meta, "in_universe": in_universe, "result": result,
            "explanation": explain_result(result, d, ds), "validation": validation}


@router.get("/companies/{code}/summary")
def company_ai_summary(code: str, ai: bool = False, ds: Dataset = Depends(dataset_dep)):
    if code not in ds.companies:
        raise HTTPException(404, "找不到公司")
    try:
        return company_summary(ds, code, risk_flags(ds, code), use_ai=ai)
    except LLMError as e:
        raise HTTPException(502, str(e)) from e


class CompareBody(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=6)
    strategy_id: int | None = None
    definition: dict | None = None
    ai: bool = False


@router.post("/compare")
def compare(body: CompareBody, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    unknown = [c for c in body.codes if c not in ds.companies]
    if unknown:
        raise HTTPException(404, f"找不到公司：{', '.join(unknown)}")
    engine = None
    strategy_meta = None
    if body.strategy_id is not None or body.definition is not None:
        raw, strategy_meta = _definition_from(EvalBody(definition=body.definition, strategy_id=body.strategy_id), session)
        d, _ = parse_definition(raw, ds)
        engine = RuleEngine(ds, d)
    i = ds.latest_index("annual")
    companies = []
    for code in body.codes:
        c = ds.companies[code]
        metrics = {m: _r(ds.point(code, m, "annual", i).value) for m in COMPARE_TABLE_METRICS}
        entry = {**c.info(), "metrics": metrics, "risk_flags": risk_flags(ds, code),
                 "radar": industry_position(ds, code, RADAR_METRICS),
                 "history": _series(ds, code, "annual", ["revenue", "net_income", "roe", "gross_margin", "debt_ratio",
                                                          "free_cash_flow", "revenue_growth", "operating_cash_flow"])}
        if engine is not None:
            r = evaluate_company(engine, code)
            entry["strategy"] = {k: r[k] for k in ("classification", "classification_label", "score", "passed",
                                                   "failed", "missing", "total", "match_ratio", "conditions")}
        companies.append(entry)
    metric_defs = {m: METRICS[m].public() for m in COMPARE_TABLE_METRICS}
    try:
        summary = compare_summary([{"code": e["code"], "name": e["name"], "metrics": e["metrics"],
                                    "strategy": {k: e.get("strategy", {}).get(k) for k in ("classification", "score")}}
                                   for e in companies], use_ai=body.ai)
    except LLMError as e:
        summary = {"mode": "error", "label": "AI 摘要失敗", "text": str(e)}
    return {"latest_annual": ds.label_at("annual", i), "companies": companies, "metric_defs": metric_defs,
            "strategy": strategy_meta, "summary": summary, "is_simulated": ds.is_simulated}
