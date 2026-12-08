"""Piotroski F-Score (Piotroski 2000, "Value Investing: The Use of Historical Financial Statement Information")
as an academic baseline. Nine binary signals for fiscal year t (the latest annual period in the dataset given,
normally a point-in-time view):

  Profitability
    1 F_ROA      ROA_t = net income_t / total assets_{t-1} (beginning of year)            > 0
    2 F_CFO      CFO_t = operating cash flow_t / total assets_{t-1}                       > 0
    3 F_ΔROA     ROA_t − ROA_{t-1} (ROA_{t-1} = net income_{t-1} / total assets_{t-2})     > 0
    4 F_ACCRUAL  CFO_t > ROA_t (cash flow exceeds accrual earnings)
  Leverage, liquidity, source of funds
    5 F_ΔLEVER   long-term debt / average total assets fell vs. t-1
                 PROXY: non-current liabilities (total liabilities − current liabilities); the FinMind data
                 has no separate long-term-debt line
    6 F_ΔLIQUID  current ratio_t − current ratio_{t-1}                                    > 0
    7 EQ_OFFER   no common equity issued in t
                 PROXY: shares outstanding_t ≤ shares_{t-1} × (1 + stock-dividend ratio in t) × 1.01
                 (stock dividends are not an offering; 1 % tolerance for employee bonus shares)
  Operating efficiency
    8 F_ΔMARGIN  gross margin_t − gross margin_{t-1}                                     > 0
    9 F_ΔTURN    asset turnover_t − asset turnover_{t-1} (sales / beginning total assets) > 0

A signal whose inputs are missing is missing (not 0). F = number of signals equal to 1; it is only compared
across companies when all nine signals are available (``complete``).
"""

from __future__ import annotations

import re

from app.indicators.dataset import Dataset
from app.lab import market

SIGNALS = [
    ("f_roa", "ROA > 0"), ("f_cfo", "營業現金流 > 0"), ("f_droa", "ROA 較前一年提高"),
    ("f_accrual", "營業現金流報酬率 > ROA（應計項目為負）"), ("f_dlever", "長期負債比率下降（以非流動負債代理）"),
    ("f_dliquid", "流動比率提高"), ("eq_offer", "未發行新股（股數未增加，已扣除股票股利）"),
    ("f_dmargin", "毛利率提高"), ("f_dturn", "資產週轉率提高"),
]
LIMITATIONS = [
    "F_ΔLEVER 以非流動負債（總負債 − 流動負債）代理原文的長期負債。",
    "EQ_OFFER 以流通在外股數變化代理（已扣除當年股票股利、容許 1% 員工酬勞配股），無法辨識私募與庫藏股。",
    "原文以稅前非常損益前淨利計算 ROA；此處使用稅後淨利。",
]
_ROC = re.compile(r"(\d+)年")


def _stock_div_ratio(code: str, year: int) -> float:
    """Stock-dividend ratio whose ex-rights day falls in calendar year `year` (per-share NT$ ÷ par 10)."""
    total = 0.0
    for r in market.dividends(code) or ():
        d = str(r.get("StockExDividendTradingDate") or "")
        if d.startswith(str(year)):
            total += (float(r.get("StockEarningsDistribution") or 0) + float(r.get("StockStatutorySurplus") or 0)) / 10
    return total


def fscore(ds: Dataset, code: str) -> dict:
    i = ds.latest_index("annual")
    label = ds.label_at("annual", i)

    def row(k):
        return ds.row(code, "annual", k)

    r0, r1, r2 = row(i), row(i - 1), row(i - 2)

    def g(r, f):
        return None if r is None else r.get(f)

    def div(a, b):
        return None if a is None or b in (None, 0) else a / b

    roa_t = div(g(r0, "net_income"), g(r1, "total_assets"))
    roa_p = div(g(r1, "net_income"), g(r2, "total_assets"))
    cfo_t = div(g(r0, "operating_cash_flow"), g(r1, "total_assets"))

    def noncur(r):
        tl, cl = g(r, "total_liabilities"), g(r, "current_liabilities")
        return None if tl is None or cl is None else tl - cl

    def avg_assets(ra, rb):
        a, b = g(ra, "total_assets"), g(rb, "total_assets")
        return None if a is None or b is None else (a + b) / 2

    lev_t = div(noncur(r0), avg_assets(r0, r1))
    lev_p = div(noncur(r1), avg_assets(r1, r2))
    cr_t = div(g(r0, "current_assets"), g(r0, "current_liabilities"))
    cr_p = div(g(r1, "current_assets"), g(r1, "current_liabilities"))
    gm_t = div(g(r0, "gross_profit"), g(r0, "revenue"))
    gm_p = div(g(r1, "gross_profit"), g(r1, "revenue"))
    to_t = div(g(r0, "revenue"), g(r1, "total_assets"))
    to_p = div(g(r1, "revenue"), g(r2, "total_assets"))
    sh_t, sh_p = g(r0, "shares_outstanding"), g(r1, "shares_outstanding")

    def gt(a, b=0.0):
        return None if a is None or b is None else int(a > b)

    eq = None
    if sh_t is not None and sh_p is not None and label is not None:
        allowed = sh_p * (1 + _stock_div_ratio(code, int(label))) * 1.01
        eq = int(sh_t <= allowed)
    sig = {
        "f_roa": gt(roa_t), "f_cfo": gt(cfo_t), "f_droa": gt(roa_t, roa_p), "f_accrual": gt(cfo_t, roa_t),
        "f_dlever": None if lev_t is None or lev_p is None else int(lev_t < lev_p),
        "f_dliquid": gt(cr_t, cr_p), "eq_offer": eq, "f_dmargin": gt(gm_t, gm_p), "f_dturn": gt(to_t, to_p),
    }
    available = [v for v in sig.values() if v is not None]
    return {"code": code, "fiscal_year": label, "signals": sig, "f_score": sum(available),
            "available": len(available), "complete": len(available) == 9,
            "inputs": {"roa": roa_t, "roa_prev": roa_p, "cfo": cfo_t, "leverage": lev_t, "leverage_prev": lev_p,
                       "current_ratio": cr_t, "current_ratio_prev": cr_p, "gross_margin": gm_t,
                       "gross_margin_prev": gm_p, "turnover": to_t, "turnover_prev": to_p,
                       "shares": sh_t, "shares_prev": sh_p}}


def score_all(ds: Dataset, codes: list[str]) -> dict[str, dict]:
    return {c: fscore(ds, c) for c in codes}
