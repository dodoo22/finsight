"""Historical profit-and-loss estimate: "if I had bought this stock on date X, what would I have now?"

Pure computation over real daily closes and dividend records (FinMind rows); no I/O here.

Assumptions (all surfaced to the user in `assumptions`):
* trades fill at the day's close: the first trading day on/after the buy date, the last on/before the sell date;
* broker fee 0.1425% per side (minimum NT$20, no broker discount), securities transaction tax 0.3% on the sale,
  both truncated to whole dollars as brokers do (both optional);
* cash dividends count when the ex-dividend date falls inside (buy, sell]; payment may come later;
* stock dividends add shares at the ex-rights date (distribution in NT$ per share ÷ par value, par NT$10 by default);
* capital reductions, rights issues, dividend income tax and the NHI supplementary premium are not modelled.
Amounts are in NT dollars (not thousands): this is about the user's own money, not company financials.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

FEE_RATE = 0.001425
FEE_MIN = 20.0
TAX_RATE = 0.003
MAX_SERIES_POINTS = 400


class PnlError(ValueError):
    """A user-facing problem with the request (Chinese message)."""


@dataclass(frozen=True)
class Bar:
    day: str  # ISO date
    close: float


def clean_prices(rows: list[dict]) -> list[Bar]:
    """FinMind TaiwanStockPrice rows -> ascending bars, dropping days without a valid close (e.g. suspensions)."""
    bars = [Bar(str(r["date"]), float(r["close"])) for r in rows if r.get("close") and float(r["close"]) > 0]
    bars.sort(key=lambda b: b.day)
    return bars


def _fee(value: float, on: bool) -> float:
    return float(max(FEE_MIN, math.floor(value * FEE_RATE))) if on and value > 0 else 0.0


def _first_on_or_after(bars: list[Bar], iso: str) -> int | None:
    for i, b in enumerate(bars):
        if b.day >= iso:
            return i
    return None


def _last_on_or_before(bars: list[Bar], iso: str) -> int | None:
    found = None
    for i, b in enumerate(bars):
        if b.day <= iso:
            found = i
        else:
            break
    return found


def _events(dividends: list[dict], start: str, end: str, par: float) -> list[dict]:
    """Cash and stock distributions whose ex-date is in (start, end], in date order."""
    out = []
    for r in dividends:
        cash = float(r.get("CashEarningsDistribution") or 0) + float(r.get("CashStatutorySurplus") or 0)
        stock = float(r.get("StockEarningsDistribution") or 0) + float(r.get("StockStatutorySurplus") or 0)
        cash_day = str(r.get("CashExDividendTradingDate") or "")
        stock_day = str(r.get("StockExDividendTradingDate") or "")
        period = str(r.get("year") or "")
        if cash > 0 and start < cash_day <= end:
            out.append({"type": "cash", "date": cash_day, "per_share": round(cash, 6), "period": period,
                        "pay_date": str(r.get("CashDividendPaymentDate") or "") or None})
        if stock > 0 and start < stock_day <= end:
            out.append({"type": "stock", "date": stock_day, "per_share": round(stock, 6), "period": period,
                        "ratio": stock / par})
    out.sort(key=lambda e: (e["date"], e["type"] != "stock"))  # stock first on the same day
    return out


def _downsample(bars: list[Bar], keep: set[int]) -> list[dict]:
    step = max(1, math.ceil(len(bars) / MAX_SERIES_POINTS))
    return [{"date": b.day, "close": b.close} for i, b in enumerate(bars)
            if i % step == 0 or i == len(bars) - 1 or i in keep]


def simulate(prices: list[dict], dividends: list[dict], buy: date, sell: date | None = None, *,
             amount: float | None = None, shares: int | None = None, include_fees: bool = True,
             include_dividends: bool = True, par: float = 10.0, allow_same_day: bool = False) -> dict:
    """`allow_same_day`: an open position bought on the latest close is valued on that same close."""
    bars = clean_prices(prices)
    if not bars:
        raise PnlError("沒有這家公司的股價資料。")
    first, last = bars[0].day, bars[-1].day
    if (amount is None) == (shares is None):
        raise PnlError("請輸入投入金額或股數其中一項。")
    if amount is not None and amount <= 0 or shares is not None and shares <= 0:
        raise PnlError("投入金額或股數必須大於 0。")

    bi = _first_on_or_after(bars, buy.isoformat())
    if bi is None:
        raise PnlError(f"買進日期晚於最後一筆股價（{last}）。")
    if buy.isoformat() < first:
        raise PnlError(f"股價資料從 {first} 開始，請選擇之後的日期。")
    si = _last_on_or_before(bars, (sell or date.fromisoformat(last)).isoformat())
    if si is None or si < bi or (si == bi and not allow_same_day):
        raise PnlError("賣出日期必須晚於買進日期（至少相隔一個交易日）。")

    b, s = bars[bi], bars[si]
    if shares is None:
        # whole shares (odd lots allowed) that the amount can pay for, fee included
        n = int(amount // (b.close * (1 + (FEE_RATE if include_fees else 0))))
        while n > 0 and n * b.close + _fee(n * b.close, include_fees) > amount:
            n -= 1
        if n <= 0:
            raise PnlError(f"金額不足以買進 1 股（{b.day} 收盤價 {b.close:,.2f} 元）。")
        shares = n

    buy_value = shares * b.close
    buy_fee = _fee(buy_value, include_fees)
    cost = buy_value + buy_fee

    held = float(shares)
    cash_div = 0.0
    events = []
    if include_dividends:
        for e in _events(dividends, b.day, s.day, par):
            if e["type"] == "cash":
                got = round(held * e["per_share"])
                cash_div += got
                events.append({**e, "shares": math.floor(held), "amount": got})
            else:
                added = math.floor(held * e["ratio"])
                held += added
                events.append({**e, "shares_added": added, "shares": math.floor(held)})
    final_shares = math.floor(held)

    sell_value = final_shares * s.close
    sell_fee = _fee(sell_value, include_fees)
    tax = float(math.floor(sell_value * TAX_RATE)) if include_fees else 0.0
    proceeds = sell_value - sell_fee - tax
    pnl = proceeds + cash_div - cost
    days = (date.fromisoformat(s.day) - date.fromisoformat(b.day)).days
    ret = pnl / cost
    annual = (1 + ret) ** (365.25 / days) - 1 if days >= 365 and ret > -1 else None

    # worst peak-to-trough fall of the position's value while held: shares × close + cash dividends received,
    # so an ex-dividend price drop is not counted as a loss (stock dividends add shares on the ex-rights day)
    evs = _events(dividends, b.day, s.day, par) if include_dividends else []
    sh, cash_in, k = float(shares), 0.0, 0
    peak, mdd, mdd_at = None, 0.0, None
    for x in bars[bi:si + 1]:
        while k < len(evs) and evs[k]["date"] <= x.day:
            if evs[k]["type"] == "cash":
                cash_in += math.floor(sh) * evs[k]["per_share"]
            else:
                sh += math.floor(math.floor(sh) * evs[k]["ratio"])
            k += 1
        v = math.floor(sh) * x.close + cash_in
        peak = v if peak is None else max(peak, v)
        dd = v / peak - 1
        if dd < mdd:
            mdd, mdd_at = dd, x.day
    window = bars[bi:si + 1]
    hi = max(window, key=lambda x: x.close)
    lo = min(window, key=lambda x: x.close)

    notes = []
    stock_days = {e["date"] for e in evs if e["type"] == "stock"}
    for k2 in range(bi + 1, si + 1):
        r = bars[k2].close / bars[k2 - 1].close - 1
        if abs(r) > 0.35 and bars[k2].day not in stock_days:
            notes.append(f"{bars[k2].day} 收盤價單日變動 {r * 100:+.0f}%，可能為股票分割、減資等未處理的股本變動，損益可能失真。")
    for r in dividends:
        d = str(r.get("date") or "")
        if float(r.get("TotalNumberOfCashCapitalIncrease") or 0) > 0 and b.day < d <= s.day:
            notes.append(f"{d} 有現金增資紀錄，試算未計入認購，損益可能失真。")
    if buy.isoformat() != b.day:
        notes.append(f"{buy.isoformat()} 非交易日，改以下一個交易日 {b.day} 的收盤價買進。")
    if sell and sell.isoformat() != s.day:
        notes.append(f"{sell.isoformat()} 非交易日或尚無股價，改以 {s.day} 的收盤價賣出。")

    lo_i = max(0, bi - 60)
    series_bars = bars[lo_i:si + 1]
    return {
        "buy": {"date": b.day, "price": b.close, "shares": shares, "value": round(buy_value), "fee": buy_fee,
                "cost": round(cost)},
        "sell": {"date": s.day, "price": s.close, "shares": final_shares, "value": round(sell_value),
                 "fee": sell_fee, "tax": tax, "proceeds": round(proceeds)},
        "dividends": {"cash": round(cash_div), "events": events},
        "pnl": round(pnl),
        "price_pnl": round(proceeds - cost),
        "return_pct": round(ret * 100, 2),
        "annualized_pct": None if annual is None else round(annual * 100, 2),
        "holding_days": days,
        "max_drawdown_pct": round(mdd * 100, 2),  # on position value incl. dividends received
        "max_drawdown_date": mdd_at,
        "high": {"date": hi.day, "price": hi.close},
        "low": {"date": lo.day, "price": lo.close},
        "price_range": {"first": first, "last": last},
        "series": _downsample(series_bars, {bi - lo_i, si - lo_i}),
        "notes": notes,
        "assumptions": [
            "以收盤價成交；金額換算股數時取整股（含零股）。",
            "手續費 0.1425%（最低 20 元，未計券商折讓）、證交稅 0.3%，皆無條件捨去。" if include_fees else "未計手續費與證交稅。",
            ("現金股利以除息日在持有期間內計入（可能尚未發放）；股票股利以每股面額 "
             f"{par:g} 元換算配股。") if include_dividends else "未計股利。",
            "股價為未還原的實際收盤價；最大跌幅以「持股市值＋已領股利」計算。未處理股票分割、減資、現金增資、"
            "股利所得稅與二代健保補充保費（偵測到疑似情況會另行提醒）。",
            "這是用歷史股價做的試算，不代表未來報酬，也不構成投資建議。",
        ],
    }
