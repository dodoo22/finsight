"""Paper trading (模擬持股): buy now, come back later and see how it went.

A simulated buy fills at the latest real close; a simulated sale fills at the latest close of the day it is made.
Prices are refreshed from FinMind when the cached copy is a few hours old (best effort; the close date used is
always shown). Only the inputs are stored (company, fill day, shares, options, sell day). Every figure is recomputed by
`app.backtest.pnl.simulate` from the cached real prices and dividend records, so the portfolio always agrees
with the data. Simulated datasets are refused: there are no real prices to trade on.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import companies as market  # market._market_rows: patched in tests
from app.api.deps import dataset_dep, session_dep
from app.backtest.pnl import PnlError, clean_prices, simulate
from app.data import finmind
from app.indicators.dataset import Dataset
from app.models import AnalysisRun, PaperTrade

router = APIRouter(prefix="/api/paper", tags=["paper"])

DATA_SOURCE = "FinMind 真實股價（未還原收盤價）"


def _require_real(ds: Dataset) -> None:
    if ds.source != finmind.SOURCE:
        raise HTTPException(409, "模擬交易需要真實股價。目前使用模擬資料，請到「設定 → 資料來源」切換為 FinMind 真實資料。")


def _run(t: PaperTrade) -> dict:
    """Open positions are valued at the latest close (refreshed); closed ones at their sale close."""
    prices, divs = market._market_rows(t.code, fresh=t.sell_date is None)
    return simulate(prices, divs, t.buy_date, t.sell_date, shares=t.shares, include_fees=t.include_fees,
                    include_dividends=t.include_dividends, allow_same_day=True)


def _value(r: dict, open_: bool) -> dict:
    """P&L as shown. Open: unrealized = market value + cash dividends - buy cost (selling costs are not deducted
    until the position is actually sold; `if_sold` gives the net after them). Closed: realized, net of all costs."""
    if not open_:
        return {"pnl": r["pnl"], "return_pct": r["return_pct"], "if_sold": None}
    cost = r["buy"]["cost"]
    pnl = r["sell"]["value"] + r["dividends"]["cash"] - cost
    return {"pnl": round(pnl), "return_pct": round(pnl / cost * 100, 2),
            "if_sold": {"pnl": r["pnl"], "return_pct": r["return_pct"], "fee": r["sell"]["fee"], "tax": r["sell"]["tax"]}}


def _row(t: PaperTrade) -> dict:
    base = {"id": t.id, "code": t.code, "name": t.name, "status": "closed" if t.sell_date else "open",
            "shares": t.shares, "include_fees": t.include_fees, "include_dividends": t.include_dividends,
            "note": t.note, "created_at": t.created_at.isoformat(),
            "source": None if t.run_id is None and not t.strategy_name else {
                "run_id": t.run_id, "strategy_name": t.strategy_name, "classification": t.classification or None,
                "score": t.score}}
    try:
        r = _run(t)
    except PnlError as e:
        return {**base, "error": str(e)}
    return {**base, "error": None, "buy": r["buy"], "sell": r["sell"], "dividends_cash": r["dividends"]["cash"],
            **_value(r, t.sell_date is None), "holding_days": r["holding_days"],
            "last_price_date": r["price_range"]["last"]}


def _totals(rows: list[dict]) -> dict:
    ok = [r for r in rows if not r["error"]]
    open_ = [r for r in ok if r["status"] == "open"]
    closed = [r for r in ok if r["status"] == "closed"]
    cost = sum(r["buy"]["cost"] for r in ok)
    pnl = sum(r["pnl"] for r in ok)
    return {
        "count": len(ok), "open_count": len(open_), "closed_count": len(closed),
        "cost": cost, "open_cost": sum(r["buy"]["cost"] for r in open_),
        "open_value": sum(r["sell"]["value"] for r in open_),  # shares × latest close
        "unrealized_pnl": sum(r["pnl"] for r in open_), "realized_pnl": sum(r["pnl"] for r in closed),
        "pnl": pnl, "return_pct": round(pnl / cost * 100, 2) if cost else None,
        "as_of": max((r["last_price_date"] for r in open_), default=None),
    }


@router.get("/trades")
def list_trades(ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    _require_real(ds)
    trades = session.scalars(select(PaperTrade).order_by(PaperTrade.buy_date.desc(), PaperTrade.id.desc())).all()
    rows = [_row(t) for t in trades]
    return {"trades": rows, "totals": _totals(rows), "data_source": DATA_SOURCE, "is_simulated": False}


class BuyBody(BaseModel):
    code: str
    amount: float | None = Field(default=None, gt=0)
    shares: int | None = Field(default=None, gt=0)
    include_fees: bool = True
    include_dividends: bool = True
    note: str = Field(default="", max_length=200)
    run_id: int | None = None  # bought from this analysis run's results (verdict and score are copied from it)
    preview: bool = False  # true: only show the order, do not save


@router.post("/trades")
def buy(body: BuyBody, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    """Simulated buy now: fills at the latest close (prices refreshed first). `preview` shows the order only."""
    _require_real(ds)
    c = ds.companies.get(body.code)
    if c is None:
        raise HTTPException(404, "找不到公司")
    prices, divs = market._market_rows(body.code, fresh=True)
    bars = clean_prices(prices)
    if not bars:
        raise HTTPException(422, "沒有這家公司的股價資料。")
    try:
        r = simulate(prices, divs, date.fromisoformat(bars[-1].day), None, amount=body.amount, shares=body.shares,
                     include_fees=body.include_fees, include_dividends=body.include_dividends, allow_same_day=True)
    except PnlError as e:
        raise HTTPException(422, str(e))
    order = {"code": c.code, "name": c.name, **r["buy"]}
    if body.preview:
        return {"order": order, "saved": False}
    src = {}
    if body.run_id is not None:
        run = session.get(AnalysisRun, body.run_id)
        if run is None:
            raise HTTPException(404, "找不到這次分析紀錄")
        hit = next((x for x in run.results if x.get("code") == c.code), {})
        src = {"run_id": run.id, "strategy_name": run.strategy_name,
               "classification": hit.get("classification", ""), "score": hit.get("score")}
    t = PaperTrade(code=c.code, name=c.name, buy_date=date.fromisoformat(r["buy"]["date"]), shares=r["buy"]["shares"],
                   include_fees=body.include_fees, include_dividends=body.include_dividends, note=body.note.strip(),
                   **src)
    session.add(t)
    session.commit()
    return {"order": order, "saved": True, "trade": _row(t)}


@router.get("/trades/{trade_id}")
def trade_detail(trade_id: int, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    _require_real(ds)
    t = session.get(PaperTrade, trade_id)
    if t is None:
        raise HTTPException(404, "找不到這筆模擬交易")
    try:
        r = _run(t)
    except PnlError as e:
        raise HTTPException(422, str(e))
    return {"trade": {"id": t.id, "status": "closed" if t.sell_date else "open", "note": t.note},
            "company": {"code": t.code, "name": t.name}, "data_source": DATA_SOURCE, "is_simulated": False,
            **r, **_value(r, t.sell_date is None)}


@router.post("/trades/{trade_id}/sell")
def sell(trade_id: int, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    """Simulated sale of the whole position now, at the latest close (prices refreshed first)."""
    _require_real(ds)
    t = session.get(PaperTrade, trade_id)
    if t is None:
        raise HTTPException(404, "找不到這筆模擬交易")
    if t.sell_date is not None:
        raise HTTPException(409, "這筆已經模擬賣出了。")
    try:
        r = _run(t)
    except PnlError as e:
        raise HTTPException(422, str(e))
    t.sell_date = date.fromisoformat(r["sell"]["date"])
    session.commit()
    return {"trade": _row(t)}


@router.post("/trades/{trade_id}/reopen")
def reopen(trade_id: int, session: Session = Depends(session_dep)):
    """Undo a simulated sale (the position is held again)."""
    t = session.get(PaperTrade, trade_id)
    if t is None:
        raise HTTPException(404, "找不到這筆模擬交易")
    t.sell_date = None
    session.commit()
    return {"ok": True}


@router.delete("/trades/{trade_id}", status_code=204)
def delete_trade(trade_id: int, session: Session = Depends(session_dep)):
    t = session.get(PaperTrade, trade_id)
    if t is not None:
        session.delete(t)
        session.commit()
