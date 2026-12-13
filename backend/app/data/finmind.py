"""FinMind importer — real financial statements for Taiwan listed / OTC companies.

Usage:
    uv run python -m app.data.finmind                 # default company list (DEFAULT_CODES)
    uv run python -m app.data.finmind --codes 2330 2317 2454
    uv run python -m app.data.finmind --refresh       # ignore the local response cache
    uv run python -m app.data.finmind --activate      # switch the app to the FinMind dataset afterwards

What was verified against the live API (2026-12-07, stock 2330):
* `TaiwanStockFinancialStatements` — long format (date, type, value, origin_name); values in NTD;
  **single-quarter** figures (2025-03-31 Revenue = 839.3 bn, the reported Q1 revenue).
* `TaiwanStockBalanceSheet` — point-in-time values in NTD (plus `*_per` common-size rows, ignored).
* `TaiwanStockCashFlowsStatement` — **year-to-date cumulative** figures (OCF 625.6 → 1122.6 → 1549.5 → 2275.0 bn),
  so single quarters are differences of consecutive YTD values. Capex (`PropertyAndPlantAndEquipment`) is negative.
* `TaiwanStockPrice` — daily close; `TaiwanStockDividend` — one row per distribution, `year` = earnings period
  in ROC calendar ("114年第1季" or "113年").
* `TaiwanStockInfo` — stock_id, stock_name, industry_category (a stock can have several rows), type twse/tpex.
* Works without a token (lower hourly quota). With FINMIND_TOKEN set it is sent as a Bearer token.

Mapping decisions (also documented in docs/DATA_SOURCES.md):
* net_income / equity use the parent-company-attributable figures (fallback: consolidated totals), so ROE and EPS
  are on the same basis.
* interest_expense comes from the cash-flow statement add-back `InterestExpense` (the income statement in FinMind
  has no separate interest line).
* interest_bearing_debt = sum of borrowing / bond lines present on the balance sheet; no such line → 0.
* shares_outstanding = ordinary share capital ÷ NT$10 par value (Taiwan default). Names ending in "*" have a
  different par value; for those, shares = net income ÷ EPS.
* Annual rows: income flows = sum of the four quarters (all four required), cash flows = Q4 year-to-date value,
  balance sheet = Q4, price = last close on/before 12-31, cash dividend per share = distributions whose earnings
  period belongs to that fiscal year.
* Financial-sector companies are skipped: their statements use a different layout (no revenue / gross profit lines).
"""

from __future__ import annotations

import argparse
import json
import re
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx
from sqlalchemy import delete, select

from app import db
from app.config import BACKEND_DIR, get_settings
from app.indicators.dataset import invalidate_dataset
from app.models import Company, DataSyncLog, FinancialStatement, utcnow

API = "https://api.finmindtrade.com/api/v4/data"
SOURCE = "finmind"
START_DATE = "2018-01-01"  # FY2018 is kept as the base year for FY2019 growth rates
CACHE_DIR = BACKEND_DIR / "data" / "finmind_cache"
MIN_INTERVAL = 1.2  # seconds between requests (politeness); the hourly quota is handled by QUOTA_WAIT
QUOTA_WAIT = 600     # on HTTP 402 (hourly quota reached) wait 10 minutes, then retry
QUOTA_MAX_WAITS = 18  # give up after 3 hours of waiting

# Large, liquid companies; at least three per industry so industry benchmarks have enough peers.
DEFAULT_CODES = [
    "2330", "2303", "2454", "3711", "2379", "6488",          # 半導體
    "2382", "2357", "2324", "3231", "2353",                  # 電腦及週邊設備
    "2308", "2327", "3037", "2383",                          # 電子零組件
    "2412", "3045", "4904",                                  # 通信網路
    "1301", "1303", "1326",                                  # 塑膠
    "2002", "2014", "2027",                                  # 鋼鐵
    "1216", "1227", "1210",                                  # 食品
    "2603", "2609", "2615",                                  # 航運
    "1101", "1102", "1108",                                  # 水泥
    "2912", "5903", "8454",                                  # 貿易百貨
]
FINANCIAL_INDUSTRIES = {"金融保險", "金融保險業", "金融業", "銀行業", "保險業", "證券業", "金控業"}
GENERIC_CATEGORIES = {"電子工業", "ETF", "ETN", "受益證券", "存託憑證", "創新板股票", "創新版股票", "其他", "大盤", "Index"}
NON_COMPANY_CATEGORIES = {"ETF", "ETN", "受益證券", "存託憑證", "大盤", "Index"}


class FinMindError(RuntimeError):
    pass


class QuotaExceeded(FinMindError):
    pass


# --------------------------------------------------------------------------------------- client
class FinMindClient:
    def __init__(self, token: str = "", refresh: bool = False, cache_dir: Path = CACHE_DIR,
                 wait_on_quota: bool = False, log=print):
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.refresh = refresh
        self.wait_on_quota = wait_on_quota  # long imports: sleep until the hourly quota resets instead of stopping
        self.log = log
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.requests = 0
        self._last = 0.0
        self.http = httpx.Client(timeout=90)

    def get(self, dataset: str, data_id: str | None = None, start_date: str | None = None) -> list[dict]:
        key = "_".join(x for x in (dataset, data_id, start_date) if x)
        path = self.cache_dir / f"{key}.json"
        if path.exists() and not self.refresh:
            return json.loads(path.read_text())
        for attempt in range(QUOTA_MAX_WAITS + 1):
            try:
                data = self._fetch(dataset, data_id, start_date)
                break
            except QuotaExceeded:
                if not self.wait_on_quota or attempt == QUOTA_MAX_WAITS:
                    raise
                self.log(f"  … 已達每小時請求上限，{QUOTA_WAIT // 60} 分鐘後重試（第 {attempt + 1} 次）")
                time.sleep(QUOTA_WAIT)
        path.write_text(json.dumps(data, ensure_ascii=False))
        return data

    def _fetch(self, dataset: str, data_id: str | None, start_date: str | None) -> list[dict]:
        wait = MIN_INTERVAL - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        params = {"dataset": dataset}
        if data_id:
            params["data_id"] = data_id
        if start_date:
            params["start_date"] = start_date
        r = self.http.get(API, params=params, headers=self.headers)
        self._last = time.monotonic()
        self.requests += 1
        try:
            body = r.json()
        except ValueError:
            raise FinMindError(f"{dataset} {data_id}: HTTP {r.status_code}，回應不是 JSON")
        status = body.get("status", r.status_code)
        if status == 402 or r.status_code == 402:
            raise QuotaExceeded(f"FinMind 請求額度已用完：{body.get('msg', '')}（請稍後再試或設定 FINMIND_TOKEN）")
        if status != 200:
            raise FinMindError(f"{dataset} {data_id}: {status} {body.get('msg', '')}")
        return body.get("data", [])


# --------------------------------------------------------------------------------------- mapping
def _pivot(rows: list[dict]) -> dict[str, dict[str, float]]:
    """long format -> {date: {type: value}} (ignores common-size *_per rows)."""
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        t = r.get("type", "")
        if t.endswith("_per") or r.get("value") is None:
            continue
        out.setdefault(r["date"], {})[t] = float(r["value"])
    return out


def _first(d: dict[str, float], *keys: str) -> float | None:
    for k in keys:
        if k in d:
            return d[k]
    return None


def _k(v: float | None) -> float | None:
    """NTD -> thousand NTD (the unit used throughout the app)."""
    return None if v is None else v / 1000


DEBT_LINES = ("ShortTermBorrowings", "ShortTermNotesAndBillsPayable", "BondsPayable", "LongtermBorrowings",
              "LongtermLiabilitiesCurrentPortion", "CurrentPortionOfBondsPayable", "CurrentPortionOfLongTermBorrowings")
AR_LINES = ("AccountsReceivableNet", "AccountsReceivableDuefromRelatedPartiesNet", "NotesReceivableNet")
# FinMind has no separate notes-payable line, so accounts payable = trade payables + related-party payables
AP_LINES = ("AccountsPayable", "AccountsPayableToRelatedParties")


def _income(d: dict[str, float]) -> dict:
    return {
        "revenue": _k(_first(d, "Revenue")),
        "cost_of_revenue": _k(_first(d, "CostOfGoodsSold")),
        "gross_profit": _k(_first(d, "GrossProfit")),
        "operating_income": _k(_first(d, "OperatingIncome")),
        "non_operating_income": _k(_first(d, "TotalNonoperatingIncomeAndExpense")),
        "pretax_income": _k(_first(d, "PreTaxIncome")),
        "income_tax": _k(_first(d, "TAX")),
        "net_income": _k(_first(d, "EquityAttributableToOwnersOfParent", "IncomeAfterTaxes")),
        "eps": _first(d, "EPS"),
    }


def _balance(d: dict[str, float]) -> dict:
    ar = [d[k] for k in AR_LINES if k in d]
    ap = [d[k] for k in AP_LINES if k in d]
    share_capital = _first(d, "OrdinaryShare", "CapitalStock")
    return {
        "total_assets": _k(_first(d, "TotalAssets")),
        "total_liabilities": _k(_first(d, "Liabilities")),
        "equity": _k(_first(d, "EquityAttributableToOwnersOfParent", "Equity")),
        "current_assets": _k(_first(d, "CurrentAssets")),
        "current_liabilities": _k(_first(d, "CurrentLiabilities")),
        "cash": _k(_first(d, "CashAndCashEquivalents")),
        "inventory": _k(_first(d, "Inventories")),
        "accounts_receivable": _k(sum(ar)) if ar else None,
        "accounts_payable": _k(sum(ap)) if ap else None,
        "ppe_net": _k(_first(d, "PropertyPlantAndEquipment")),
        "interest_bearing_debt": _k(sum(d.get(k, 0.0) for k in DEBT_LINES)),
        # share capital (NTD) / NT$10 par = shares; / 1000 = thousand shares
        "shares_outstanding": None if share_capital is None else share_capital / 10 / 1000,
    }


CF_FIELDS = {
    "operating_cash_flow": ("CashFlowsFromOperatingActivities", "NetCashInflowFromOperatingActivities"),
    "investing_cash_flow": ("CashProvidedByInvestingActivities",),
    "financing_cash_flow": ("CashFlowsProvidedFromFinancingActivities",),
    "capex": ("PropertyAndPlantAndEquipment",),
    "interest_expense": ("InterestExpense",),
}


def _cashflow_ytd(d: dict[str, float]) -> dict:
    out = {}
    for field, keys in CF_FIELDS.items():
        v = _first(d, *keys)
        if v is not None and field == "capex":
            v = -v  # FinMind reports the outflow as a negative number; the app stores capex as a positive amount
        out[field] = _k(v)
    return out


QUARTER_END = {3: 1, 6: 2, 9: 3, 12: 4}


def _yq(iso: str) -> tuple[int, int] | None:
    y, m, _ = iso.split("-")
    q = QUARTER_END.get(int(m))
    return (int(y), q) if q else None


def _quarter_end(y: int, q: int) -> date:
    return date(y, q * 3, 31 if q in (1, 4) else 30)


DIV_PERIOD = re.compile(r"(\d+)年")


def _dividends_by_year(rows: list[dict]) -> dict[int, float]:
    out: dict[int, float] = {}
    for r in rows:
        m = DIV_PERIOD.search(str(r.get("year", "")))
        if not m:
            continue
        fy = int(m.group(1)) + 1911
        cash = (r.get("CashEarningsDistribution") or 0) + (r.get("CashStatutorySurplus") or 0)
        out[fy] = out.get(fy, 0.0) + float(cash)
    return out


def _close_on_or_before(prices: list[tuple[str, float]], day: date) -> float | None:
    iso = day.isoformat()
    best = None
    for d, close in prices:  # sorted ascending
        if d <= iso:
            best = close
        else:
            break
    return best


@dataclass
class CompanyImport:
    code: str
    name: str
    industry: str
    market: str
    quarterly: list[dict]
    annual: list[dict]
    notes: list[str]


def build_company(code: str, info: dict, income: list[dict], balance: list[dict], cashflow: list[dict],
                  price: list[dict], dividend: list[dict]) -> CompanyImport:
    inc, bal, cf = _pivot(income), _pivot(balance), _pivot(cashflow)
    prices = sorted((p["date"], float(p["close"])) for p in price if p.get("close"))
    divs = _dividends_by_year(dividend)
    notes: list[str] = []

    periods = sorted({yq for src in (inc, bal, cf) for yq in (_yq(k) for k in src) if yq})
    # single-quarter cash flows from year-to-date values
    ytd = {yq: _cashflow_ytd(cf[_quarter_end(*yq).isoformat()]) for yq in periods if _quarter_end(*yq).isoformat() in cf}

    quarterly: list[dict] = []
    for (y, q) in periods:
        key = _quarter_end(y, q).isoformat()
        row = {"fiscal_year": y, "fiscal_quarter": q, "period_end": _quarter_end(y, q)}
        row.update(_income(inc[key]) if key in inc else {k: None for k in _income({})})
        row.update(_balance(bal[key]) if key in bal else {k: None for k in _balance({})})
        cur = ytd.get((y, q))
        prev = ytd.get((y, q - 1)) if q > 1 else None
        for f in CF_FIELDS:
            if cur is None or cur[f] is None:
                row[f] = None
            elif q == 1:
                row[f] = cur[f]
            elif prev is None or prev[f] is None:
                row[f] = None  # cannot split a YTD figure without the previous quarter
            else:
                row[f] = cur[f] - prev[f]
        row["close_price"] = _close_on_or_before(prices, row["period_end"])
        row["cash_dividend_per_share"] = None  # dividends are only meaningful on an annual basis
        quarterly.append(row)

    by_yq = {(r["fiscal_year"], r["fiscal_quarter"]): r for r in quarterly}
    annual: list[dict] = []
    for y in sorted({y for (y, _) in periods}):
        qs = [by_yq.get((y, q)) for q in range(1, 5)]
        q4 = qs[3]
        if q4 is None:
            continue  # fiscal year not complete yet
        row = {"fiscal_year": y, "fiscal_quarter": 0, "period_end": date(y, 12, 31)}
        for f in ("revenue", "cost_of_revenue", "gross_profit", "operating_income", "non_operating_income",
                  "pretax_income", "income_tax", "net_income", "eps"):
            vals = [r.get(f) if r else None for r in qs]
            row[f] = None if any(v is None for v in vals) else sum(vals)
        for f in _balance({}):
            row[f] = q4.get(f)
        y_cur = ytd.get((y, 4))
        for f in CF_FIELDS:
            row[f] = None if y_cur is None else y_cur[f]
        row["close_price"] = _close_on_or_before(prices, date(y, 12, 31))
        row["cash_dividend_per_share"] = divs.get(y, 0.0 if dividend else None)
        annual.append(row)

    # A "*" after the name marks a par value other than NT$10 on TWSE/TPEx, so capital ÷ 10 is wrong.
    # Use net income ÷ EPS (weighted-average shares) instead; unusable when EPS is ~0.
    if info["stock_name"].endswith("*"):
        for r in quarterly + annual:
            ni, eps = r.get("net_income"), r.get("eps")
            r["shares_outstanding"] = ni / eps if ni is not None and eps and abs(eps) >= 0.05 else None
        notes.append("面額非 10 元，股數以淨利 ÷ EPS 估算")
    if not dividend:
        notes.append("無股利資料")
    return CompanyImport(code, info["stock_name"], info["industry"], info["market"], quarterly, annual, notes)


def company_info(rows: list[dict]) -> dict[str, dict]:
    """stock_id -> {stock_name, industry, market}; prefers a specific industry over generic groupings and
    merges FinMind's spelling variants of the same industry (e.g. 「其他電子類」/「其他電子業」)."""
    out: dict[str, dict] = {}
    for r in rows:
        sid = r["stock_id"]
        cat = r.get("industry_category") or ""
        market = {"twse": "上市", "tpex": "上櫃"}.get(r.get("type", ""))
        if market is None:
            continue
        cur = out.get(sid)
        if cur is None or (cur["industry"] in GENERIC_CATEGORIES and cat not in GENERIC_CATEGORIES):
            out[sid] = {"stock_name": r["stock_name"], "industry": cat, "market": market}
    canon = normalise_industries({v["industry"] for v in out.values()})
    for v in out.values():
        v["industry"] = canon.get(v["industry"], v["industry"])
    return out


INDUSTRY_ALIASES = {"觀光事業": "觀光餐旅"}  # TWSE renamed the category in 2023


def normalise_industries(names: set[str]) -> dict[str, str]:
    """Map variants ending in 類 to the 業 form (or the bare name) when that form exists."""
    out = dict(INDUSTRY_ALIASES)
    for n in names:
        if n.endswith("類"):
            stem = n[:-1]
            if stem + "業" in names:
                out[n] = stem + "業"
            elif stem in names:
                out[n] = stem
    return out


def all_company_codes(infos: dict[str, dict]) -> list[str]:
    """Every listed / OTC common stock with a regular (non-financial) statement layout."""
    return sorted(code for code, v in infos.items()
                  if re.fullmatch(r"[1-9]\d{3}", code)
                  and v["industry"] not in FINANCIAL_INDUSTRIES | NON_COMPANY_CATEGORIES)


# --------------------------------------------------------------------------------------- import
def import_companies(codes: list[str] | None, refresh: bool = False, log=print, wait_on_quota: bool = False,
                     checkpoint_every: int = 100) -> dict:
    """Import the given codes (None = every non-financial listed / OTC company)."""
    client = FinMindClient(get_settings().finmind_token, refresh=refresh, wait_on_quota=wait_on_quota, log=log)
    infos = company_info(client.get("TaiwanStockInfo"))
    if codes is None:
        codes = all_company_codes(infos)
        log(f"全部模式：{len(codes)} 家（已排除金融業、ETF 等）")
    imported, skipped, errors = [], [], []
    stop_reason = None
    for i, code in enumerate(codes, 1):
        info = infos.get(code)
        if info is None:
            skipped.append(f"{code}：TaiwanStockInfo 查無上市／上櫃資料")
            continue
        if info["industry"] in FINANCIAL_INDUSTRIES:
            skipped.append(f"{code} {info['stock_name']}：金融業財報格式不同，暫不支援")
            continue
        try:
            data = [client.get(ds, code, START_DATE) for ds in (
                "TaiwanStockFinancialStatements", "TaiwanStockBalanceSheet", "TaiwanStockCashFlowsStatement",
                "TaiwanStockPrice", "TaiwanStockDividend")]
        except QuotaExceeded as e:
            stop_reason = str(e)
            break
        except (FinMindError, httpx.HTTPError) as e:
            errors.append(f"{code}：{e}")
            continue
        ci = build_company(code, info, *data)
        if not ci.annual and not ci.quarterly:
            skipped.append(f"{code} {info['stock_name']}：FinMind 無財報資料")
            continue
        _store(ci)
        imported.append(ci)
        log(f"  ✓ [{i}/{len(codes)}] {code} {ci.name}（{ci.industry}）年度 {len(ci.annual)} 期、季度 {len(ci.quarterly)} 期"
            + (f"；{'、'.join(ci.notes)}" if ci.notes else ""))
        if checkpoint_every and i % checkpoint_every == 0 and i < len(codes):
            # lets the running app pick up what has been imported so far
            with db.SessionLocal() as s:
                s.add(DataSyncLog(source=SOURCE, status="running", record_count=0, finished_at=utcnow(),
                                  message=f"FinMind 匯入進行中：{i}/{len(codes)}"))
                s.commit()

    status = "ok" if not (errors or stop_reason) else ("partial" if imported else "error")
    msg = f"FinMind 匯入 {len(imported)} 家；略過 {len(skipped)}；錯誤 {len(errors)}；API 請求 {client.requests} 次"
    if stop_reason:
        msg += f"；中止：{stop_reason}"
    details = skipped + errors
    if details:
        msg += "。" + "；".join(details[:10])
    n_rows = sum(len(c.annual) + len(c.quarterly) for c in imported)
    with db.SessionLocal() as s:
        s.add(DataSyncLog(source=SOURCE, status=status, record_count=n_rows, finished_at=utcnow(), message=msg))
        s.commit()
    invalidate_dataset()
    return {"status": status, "imported": [c.code for c in imported], "skipped": skipped, "errors": errors,
            "stopped": stop_reason, "requests": client.requests, "message": msg}


def _store(ci: CompanyImport) -> None:
    with db.SessionLocal() as s:
        s.execute(delete(FinancialStatement).where(FinancialStatement.company_code == ci.code))
        c = s.get(Company, ci.code)
        if c is None:
            c = Company(code=ci.code)
            s.add(c)
        c.name, c.industry, c.market = ci.name, ci.industry, ci.market
        c.description = "資料來源：FinMind（真實財報資料）"
        c.is_simulated, c.data_source = False, SOURCE
        for ptype, rows in (("quarterly", ci.quarterly), ("annual", ci.annual)):
            for r in rows:
                s.add(FinancialStatement(company_code=ci.code, period_type=ptype, data_source=SOURCE,
                                         is_simulated=False, announce_date=None, **r))
        s.commit()


def imported_count() -> int:
    with db.SessionLocal() as s:
        return len(s.scalars(select(Company.code).where(Company.data_source == SOURCE)).all())


def main() -> None:
    from app.data.seed import create_tables
    from app.data.sources import set_active_source

    ap = argparse.ArgumentParser(description="匯入 FinMind 真實財報資料")
    ap.add_argument("--codes", nargs="*", help="股票代號（預設為內建清單）")
    ap.add_argument("--all", action="store_true", help="匯入全部上市櫃非金融業公司（達到額度上限時自動等待後續傳）")
    ap.add_argument("--refresh", action="store_true", help="忽略本機快取，重新向 FinMind 下載")
    ap.add_argument("--activate", action="store_true", help="匯入後將系統切換為 FinMind 資料")
    args = ap.parse_args()
    create_tables()
    codes = None if args.all else (args.codes or DEFAULT_CODES)
    print(f"FinMind 匯入{'全部公司' if codes is None else f' {len(codes)} 家'}"
          f"（{'使用 token' if get_settings().finmind_token else '未設定 token，額度較低'}）", flush=True)
    res = import_companies(codes, refresh=args.refresh, wait_on_quota=args.all,
                           log=lambda m: print(m, flush=True))
    print(res["message"])
    if args.activate and res["imported"]:
        with db.SessionLocal() as s:
            set_active_source(s, SOURCE)
        print("已切換為 FinMind 資料。")


if __name__ == "__main__":
    main()
