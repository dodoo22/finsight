"""Portfolio-level performance on real, unadjusted closes with dividends booked as they happen.

Value of the portfolio on each trading day = Σ shares × close (carried forward) + cash, where cash holds the
uninvested remainder and cash dividends received (on the ex-dividend day, not reinvested). Stock dividends add
shares on the ex-rights day (per-share amount ÷ par NT$10). Drawdown, volatility and Sharpe are computed on that
value series, so ex-dividend price drops are not counted as losses.

Not handled (flagged, never silently adjusted): stock splits / reverse splits, capital reductions and cash
capital increases. A day-over-day close move beyond ±35 % (Taiwan's daily limit is ±10 %) without a stock
dividend that day is reported as a probable corporate action, and a price series that stops before the end of
the period is reported as a gap (possible delisting / suspension; the last close is carried).
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.backtest.pnl import FEE_MIN, FEE_RATE, TAX_RATE
from app.lab import market

TRADING_DAYS = 252
GAP_DAYS = 30           # last close more than this many days before the end -> data gap
JUMP = 0.35             # |close_t / close_{t-1} - 1| beyond this -> probable corporate action
ENTRY_WINDOW = 10       # first close must be within this many days after the start
PAR = 10.0


def fee(value: float, on: bool) -> float:
    return float(max(FEE_MIN, math.floor(value * FEE_RATE))) if on and value > 0 else 0.0


def _events(code: str, start: str, end: str) -> list[dict]:
    rows = market.dividends(code) or ()
    out = []
    for r in rows:
        cash = float(r.get("CashEarningsDistribution") or 0) + float(r.get("CashStatutorySurplus") or 0)
        stock = float(r.get("StockEarningsDistribution") or 0) + float(r.get("StockStatutorySurplus") or 0)
        cd, sd = str(r.get("CashExDividendTradingDate") or ""), str(r.get("StockExDividendTradingDate") or "")
        if cash > 0 and start < cd <= end:
            out.append({"type": "cash", "date": cd, "per_share": cash})
        if stock > 0 and start < sd <= end:
            out.append({"type": "stock", "date": sd, "per_share": stock})
        if float(r.get("TotalNumberOfCashCapitalIncrease") or 0) > 0:
            d = str(r.get("date") or "")
            if start < d <= end:
                out.append({"type": "capital_increase", "date": d, "per_share": 0.0})
    out.sort(key=lambda e: (e["date"], e["type"] != "stock"))
    return out


@dataclass
class Position:
    code: str
    weight: float
    shares: float = 0.0
    cost: float = 0.0
    entry_date: str | None = None
    entry_price: float | None = None
    last_close: float | None = None
    cash_div: float = 0.0
    flags: list[str] = field(default_factory=list)
    excluded: str | None = None


def stock_return(code: str, start: date, end: date, include_dividends: bool = True) -> dict:
    """Simple total return of one share bought at the first close on/after `start`, held to `end` (no fees)."""
    px = market.prices(code)
    s, e = start.isoformat(), end.isoformat()
    days = [d for d, _ in px]
    i = bisect.bisect_left(days, s)
    if i >= len(px) or px[i][0] > (start + timedelta(days=ENTRY_WINDOW)).isoformat():
        return {"code": code, "return_pct": None, "reason": "選股日附近沒有股價"}
    j = bisect.bisect_right(days, e) - 1
    if j <= i:
        return {"code": code, "return_pct": None, "reason": "觀察期間內沒有後續股價"}
    shares, cash = 1.0, 0.0
    flags = []
    if include_dividends:
        for ev in _events(code, px[i][0], px[j][0]):
            if ev["type"] == "cash":
                cash += shares * ev["per_share"]
            elif ev["type"] == "stock":
                shares += shares * ev["per_share"] / PAR
            else:
                flags.append(f"{ev['date']} 有現金增資（未處理）")
    flags += _jumps(code, px, i, j, include_dividends)
    if (date.fromisoformat(px[j][0]) + timedelta(days=GAP_DAYS)) < end:
        flags.append(f"股價只到 {px[j][0]}（可能下市或停牌），以最後收盤價計算")
    ret = (shares * px[j][1] + cash) / px[i][1] - 1
    return {"code": code, "return_pct": round(ret * 100, 4), "entry": px[i][0], "exit": px[j][0], "flags": flags}


def _jumps(code: str, px, i: int, j: int, divs_on: bool) -> list[str]:
    stock_days = {e["date"] for e in _events(code, px[i][0], px[j][0]) if e["type"] == "stock"} if divs_on else set()
    out = []
    for k in range(i + 1, j + 1):
        r = px[k][1] / px[k - 1][1] - 1
        if abs(r) > JUMP and px[k][0] not in stock_days:
            out.append(f"{px[k][0]} 收盤價單日變動 {r * 100:+.0f}%，可能為股票分割、減資等未處理的股本變動")
    return out


def simulate(weights: dict[str, float], start: date, end: date, capital: float, include_fees: bool = True,
             include_dividends: bool = True, rf_pct: float = 1.5, max_points: int = 400) -> dict:
    """Buy every holding at its first close on/after `start` (within ENTRY_WINDOW days), hold to `end`, sell."""
    s, e = start.isoformat(), end.isoformat()
    tw = sum(w for w in weights.values() if w > 0)
    positions = {c: Position(c, w / tw) for c, w in weights.items() if w > 0} if tw > 0 else {}
    series: dict[str, tuple] = {}
    cash = 0.0
    for c, p in positions.items():
        px = market.prices(c)
        days = [d for d, _ in px]
        i = bisect.bisect_left(days, s)
        if i >= len(px) or px[i][0] > (start + timedelta(days=ENTRY_WINDOW)).isoformat():
            p.excluded = "選股日附近沒有股價（未上市、停牌或無資料）"
            cash += capital * p.weight
            continue
        j = bisect.bisect_right(days, e) - 1
        if j <= i:
            p.excluded = "觀察期間內沒有後續股價"
            cash += capital * p.weight
            continue
        price = px[i][1]
        budget = capital * p.weight
        n = math.floor(budget / (price * (1 + (FEE_RATE if include_fees else 0))))
        while n > 0 and n * price + fee(n * price, include_fees) > budget:
            n -= 1
        if n <= 0:
            p.excluded = f"分配金額不足以買進 1 股（{px[i][0]} 收盤價 {price:,.2f} 元）"
            cash += budget
            continue
        p.shares, p.entry_date, p.entry_price, p.last_close = float(n), px[i][0], price, price
        p.cost = n * price + fee(n * price, include_fees)
        cash += budget - p.cost
        series[c] = px[i:j + 1]
        p.flags += _jumps(c, px, i, j, include_dividends)
        if (date.fromisoformat(px[j][0]) + timedelta(days=GAP_DAYS)) < end:
            p.flags.append(f"股價只到 {px[j][0]}（可能下市或停牌），之後以最後收盤價計算")

    held = [c for c, p in positions.items() if p.excluded is None]
    calendar = sorted({d for c in held for d, _ in series[c]})
    events = {c: _events(c, positions[c].entry_date, e) for c in held}
    for c in held:
        for ev in events[c]:
            if ev["type"] == "capital_increase":
                positions[c].flags.append(f"{ev['date']} 有現金增資（未處理認購）")
    idx = {c: 0 for c in held}
    ev_idx = {c: 0 for c in held}
    values: list[tuple[str, float]] = []
    for d in calendar:
        total = cash
        for c in held:
            p = positions[c]
            px = series[c]
            while idx[c] < len(px) and px[idx[c]][0] <= d:
                p.last_close = px[idx[c]][1]
                idx[c] += 1
            evs = events[c]
            while include_dividends and ev_idx[c] < len(evs) and evs[ev_idx[c]]["date"] <= d:
                ev = evs[ev_idx[c]]
                if ev["type"] == "cash":
                    got = p.shares * ev["per_share"]
                    p.cash_div += got
                    cash += got
                    total += got
                elif ev["type"] == "stock":
                    p.shares += math.floor(p.shares * ev["per_share"] / PAR)
                ev_idx[c] += 1
            total += p.shares * (p.last_close or 0)
        values.append((d, total))

    # liquidate at the end: selling fee and transaction tax
    final_cash = cash
    out_positions = []
    for c, p in positions.items():
        if p.excluded:
            out_positions.append({"code": c, "weight": round(p.weight, 6), "excluded": p.excluded})
            continue
        sell_value = p.shares * (p.last_close or 0)
        costs = fee(sell_value, include_fees) + (math.floor(sell_value * TAX_RATE) if include_fees else 0)
        final_cash += sell_value - costs
        net = sell_value - costs + p.cash_div
        out_positions.append({
            "code": c, "weight": round(p.weight, 6), "excluded": None, "entry_date": p.entry_date,
            "entry_price": p.entry_price, "exit_date": series[c][-1][0], "exit_price": p.last_close,
            "shares": p.shares, "cost": round(p.cost), "cash_dividends": round(p.cash_div),
            "final_value": round(net), "return_pct": round((net / p.cost - 1) * 100, 4) if p.cost else None,
            "flags": p.flags})
    if values:
        values[-1] = (values[-1][0], final_cash)
    stats = nav_stats(values, capital, rf_pct)
    return {"positions": out_positions, "nav": downsample(values, capital, max_points), **stats,
            "invested_count": len(held), "excluded_count": len(positions) - len(held)}


def nav_stats(values: list[tuple[str, float]], capital: float, rf_pct: float = 1.5) -> dict:
    if not values or capital <= 0:
        return {"total_return_pct": None, "annualized_pct": None, "max_drawdown_pct": None, "volatility_pct": None,
                "sharpe": None, "days": 0, "start": None, "end": None}
    v = [x for _, x in values]
    total = v[-1] / capital - 1
    days = (date.fromisoformat(values[-1][0]) - date.fromisoformat(values[0][0])).days
    years = days / 365.25
    annual = (1 + total) ** (1 / years) - 1 if years > 0 and total > -1 else None
    peak, mdd = capital, 0.0
    for x in v:
        peak = max(peak, x)
        mdd = min(mdd, x / peak - 1)
    rets = [v[k] / v[k - 1] - 1 for k in range(1, len(v)) if v[k - 1] > 0]
    vol = None
    if len(rets) > 1:
        m = sum(rets) / len(rets)
        vol = math.sqrt(sum((r - m) ** 2 for r in rets) / (len(rets) - 1)) * math.sqrt(TRADING_DAYS)
    sharpe = (annual - rf_pct / 100) / vol if annual is not None and vol else None
    return {"total_return_pct": round(total * 100, 4), "annualized_pct": None if annual is None else round(annual * 100, 4),
            "max_drawdown_pct": round(mdd * 100, 4), "volatility_pct": None if vol is None else round(vol * 100, 4),
            "sharpe": None if sharpe is None else round(sharpe, 4), "days": days,
            "start": values[0][0], "end": values[-1][0], "short_period": days < 365}


def downsample(values: list[tuple[str, float]], capital: float, max_points: int) -> list[dict]:
    if not values:
        return []
    step = max(1, math.ceil(len(values) / max_points))
    return [{"date": d, "value": round(x, 2), "cum_return_pct": round((x / capital - 1) * 100, 4)}
            for k, (d, x) in enumerate(values) if k % step == 0 or k == len(values) - 1]


def index_series(series: tuple[tuple[str, float], ...], start: date, end: date, capital: float,
                 rf_pct: float = 1.5, max_points: int = 400) -> dict:
    """A total-return index rebased to `capital` over [start, end] (the market benchmark)."""
    s, e = start.isoformat(), end.isoformat()
    pts = [(d, x) for d, x in series if s <= d <= e and x > 0]
    if len(pts) < 2:
        return {"available": False, "reason": "基準指數在此期間沒有足夠資料"}
    base = pts[0][1]
    values = [(d, capital * x / base) for d, x in pts]
    return {"available": True, "nav": downsample(values, capital, max_points), **nav_stats(values, capital, rf_pct)}
