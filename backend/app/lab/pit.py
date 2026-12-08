"""Point-in-time (PIT) view of the dataset: only what an investor could have known on a given day.

Announcement dates
------------------
The FinMind import does not carry the actual filing date of each report, so every period is treated as
available on its **statutory filing deadline** (a conservative delay; most companies file earlier):

    Q1 → 05-15, Q2 → 08-14, Q3 → 11-14 of the same year; Q4 / annual → 03-31 of the next year

(non-financial TWSE/TPEx companies, Securities and Exchange Act art. 36). A report filed late would still be
treated as available on the deadline; that limitation is reported with every result.

Dividends
---------
The annual row's ``cash_dividend_per_share`` (used by dividend yield) is rebuilt from the dividend records whose
``AnnouncementDate`` is on or before the as-of day; a year whose dividend was not announced yet is missing,
never 0.

Because every indicator only looks backwards (``Ctx.raw(lag >= 0)``), cutting the global period axis at the
last available period is enough to stop look-ahead; metrics are recomputed on the cut rows anyway so that a
user-chosen first fiscal year really hides the earlier statements.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from dataclasses import replace
from datetime import date

from app.indicators.dataset import CompanyData, Dataset, compute_metrics
from app.lab import market

DEADLINE_NOTE = ("財報公告日採法定申報期限的保守假設（Q1 5/15、Q2 8/14、Q3 11/14、年報與 Q4 次年 3/31），"
                 "而非實際公告日；逾期申報的公司仍會被視為在期限當天可取得。")


def available_on(year: int, quarter: int) -> date:
    """Conservative day a period's statements are known to the market (quarter 0 = annual)."""
    if quarter in (0, 4):
        return date(year + 1, 3, 31)
    return {1: date(year, 5, 15), 2: date(year, 8, 14), 3: date(year, 11, 14)}[quarter]


def _yq(label: str) -> tuple[int, int]:
    if "Q" in label:
        y, q = label.split("Q")
        return int(y), int(q)
    return int(label), 0


_ROC_YEAR = re.compile(r"(\d+)年")


def announced_cash_dividend(code: str, fiscal_year: int, as_of: date) -> tuple[float | None, str]:
    """Cash dividend per share from FY earnings that had been announced by `as_of`.

    Returns (value, how): value None means "not known yet" (never treated as 0)."""
    rows = market.dividends(code)
    if rows is None:
        return None, "no_records"
    fy_rows = []
    for r in rows:
        m = _ROC_YEAR.search(str(r.get("year", "")))
        if m and int(m.group(1)) + 1911 == fiscal_year:
            fy_rows.append(r)
    known = [r for r in fy_rows if (r.get("AnnouncementDate") or "9999") <= as_of.isoformat()]
    if known:
        return sum(float(r.get("CashEarningsDistribution") or 0) + float(r.get("CashStatutorySurplus") or 0)
                   for r in known), "announced"
    if fy_rows:
        return None, "not_announced_yet"
    # no record for that year at all: a non-payer is only certain once the AGM season is over
    return (0.0, "none_paid") if as_of >= date(fiscal_year + 1, 7, 1) else (None, "not_announced_yet")


def _cut(labels: list[str], as_of: date, fy_start: int | None, fy_end: int | None) -> list[int]:
    keep = []
    for i, lbl in enumerate(labels):
        y, q = _yq(lbl)
        if available_on(y, q) > as_of:
            continue
        if fy_start is not None and y < fy_start:
            continue
        if fy_end is not None and y > fy_end:
            continue
        keep.append(i)
    return keep


def build_pit(ds: Dataset, as_of: date, fy_start: int | None = None, fy_end: int | None = None) -> Dataset:
    keep = {f: _cut(ds.periods[f], as_of, fy_start, fy_end) for f in ds.periods}
    if not keep["annual"]:
        raise ValueError(f"{as_of.isoformat()} 時尚無任何可取得的年度財報（資料最早為 {ds.periods['annual'][0]} 年度，"
                         f"依保守假設於 {available_on(int(ds.periods['annual'][0]), 0).isoformat()} 才可取得）。")
    companies: dict[str, CompanyData] = {}
    for code, c in ds.companies.items():
        rows = {}
        for f, idxs in keep.items():
            cut = [dict(c.rows[f][i]) for i in idxs]
            if f == "annual":
                for r in cut:
                    if not r.get("_absent"):
                        r["cash_dividend_per_share"], _ = announced_cash_dividend(code, r["fiscal_year"], as_of)
            rows[f] = cut
        nc = replace(c, rows=rows)
        nc.metrics = {f: compute_metrics(rows[f], f) for f in rows}
        companies[code] = nc
    periods = {f: [ds.periods[f][i] for i in keep[f]] for f in keep}
    meta = {f: [{"label": lbl, "period_end": None, "announce_date": available_on(*_yq(lbl))} for lbl in periods[f]]
            for f in periods}
    return Dataset(companies, periods, meta, ds.source)


# small cache: (dataset identity, as_of, fy_start, fy_end) -> PIT dataset
_lock = threading.Lock()
_cache: OrderedDict[tuple, Dataset] = OrderedDict()
_MAX = 6


def pit_dataset(ds: Dataset, as_of: date, fy_start: int | None = None, fy_end: int | None = None) -> Dataset:
    key = (id(ds), as_of, fy_start, fy_end)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    pds = build_pit(ds, as_of, fy_start, fy_end)
    with _lock:
        _cache[key] = pds
        while len(_cache) > _MAX:
            _cache.popitem(last=False)
    return pds


def pit_summary(pds: Dataset, as_of: date) -> dict:
    ann, qtr = pds.periods["annual"], pds.periods["quarterly"]
    return {"as_of": as_of.isoformat(), "latest_annual": ann[-1] if ann else None,
            "latest_quarter": qtr[-1] if qtr else None, "annual_periods": ann,
            "latest_annual_available_on": available_on(int(ann[-1]), 0).isoformat() if ann else None,
            "announce_rule": DEADLINE_NOTE}
