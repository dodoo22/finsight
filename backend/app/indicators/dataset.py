"""In-memory analytical dataset built from the database.

All companies are aligned on a *global* period axis per frequency, so "latest annual" means the same
fiscal year for everybody. A company that has not published that period gets a missing value rather
than silently falling back to an older report.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.sources import get_active_source, source_label
from app.indicators.registry import METRICS, Ctx, MissingValue
from app.models import RAW_FIELDS, AppSetting, Company, DataSyncLog, FinancialStatement

FREQUENCIES = ("annual", "quarterly")


@dataclass
class MetricPoint:
    value: float | None
    reason: str | None = None
    code: str | None = None  # missing_input | invalid_denominator | insufficient_history | not_reported
    inputs: dict[str, float] = field(default_factory=dict)


@dataclass
class CompanyData:
    code: str
    name: str
    industry: str
    market: str
    description: str
    is_simulated: bool
    data_source: str
    rows: dict[str, list[dict]]  # frequency -> aligned rows (index = global period index)
    metrics: dict[str, dict[str, list[MetricPoint]]] = field(default_factory=dict)  # freq -> metric -> points

    def info(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "industry": self.industry,
            "market": self.market,
            "description": self.description,
            "is_simulated": self.is_simulated,
            "data_source": self.data_source,
        }


def period_label(year: int, quarter: int) -> str:
    return str(year) if quarter == 0 else f"{year}Q{quarter}"


class Dataset:
    def __init__(self, companies: dict[str, CompanyData], periods: dict[str, list[str]],
                 period_meta: dict[str, list[dict]], source: str = "simulated"):
        self.source = source
        self.companies = companies
        self.periods = periods  # freq -> ordered labels (ascending)
        self.period_meta = period_meta
        self.industries = sorted({c.industry for c in companies.values()})
        self.is_simulated = any(c.is_simulated for c in companies.values())

    # ------------------------------------------------------------------ helpers
    def latest_index(self, frequency: str) -> int:
        return len(self.periods[frequency]) - 1

    def label_at(self, frequency: str, idx: int) -> str | None:
        if 0 <= idx < len(self.periods[frequency]):
            return self.periods[frequency][idx]
        return None

    def point(self, code: str, metric: str, frequency: str, idx: int) -> MetricPoint:
        if idx < 0:
            return MetricPoint(None, "歷史資料期間不足", "insufficient_history")
        series = self.companies[code].metrics[frequency].get(metric)
        if series is None:
            return MetricPoint(None, f"指標 {metric} 不支援{'年度' if frequency == 'annual' else '季度'}資料", "unsupported")
        if idx >= len(series):
            return MetricPoint(None, "期間超出資料範圍", "insufficient_history")
        return series[idx]

    def row(self, code: str, frequency: str, idx: int) -> dict | None:
        rows = self.companies[code].rows[frequency]
        if 0 <= idx < len(rows) and not rows[idx].get("_absent"):
            return rows[idx]
        return None

    def peers(self, industry: str | None) -> list[str]:
        return [c.code for c in self.companies.values() if industry is None or c.industry == industry]

    def summary(self) -> dict:
        ann = self.periods["annual"]
        qtr = self.periods["quarterly"]
        latest_announce = None
        for meta in self.period_meta.values():
            for m in meta:
                if m.get("announce_date") and (latest_announce is None or m["announce_date"] > latest_announce):
                    latest_announce = m["announce_date"]
        return {
            "company_count": len(self.companies),
            "industries": self.industries,
            "annual_periods": ann,
            "quarterly_periods": qtr,
            "latest_annual": ann[-1] if ann else None,
            "latest_quarter": qtr[-1] if qtr else None,
            "latest_announce_date": latest_announce.isoformat() if isinstance(latest_announce, date) else None,
            "is_simulated": self.is_simulated,
            "source": self.source,
            "source_label": source_label(self.source),
            "data_sources": sorted({c.data_source for c in self.companies.values()}),
        }


def compute_metrics(rows: list[dict], frequency: str) -> dict[str, list[MetricPoint]]:
    out: dict[str, list[MetricPoint]] = {}
    for key, m in METRICS.items():
        if frequency not in m.frequencies:
            continue
        pts: list[MetricPoint] = []
        for i, row in enumerate(rows):
            if row.get("_absent"):
                pts.append(MetricPoint(None, f"{row['label']} 期間無財報資料", "not_reported"))
                continue
            ctx = Ctx(rows, i, frequency)
            try:
                v = m.compute(ctx)
                pts.append(MetricPoint(float(v), None, None, dict(ctx.inputs)))
            except MissingValue as e:
                pts.append(MetricPoint(None, e.reason, e.code, dict(ctx.inputs)))
            except ZeroDivisionError:
                pts.append(MetricPoint(None, "分母為 0，無法計算", "invalid_denominator", dict(ctx.inputs)))
        out[key] = pts
    return out


def build_dataset(session: Session, source: str | None = None) -> Dataset:
    """Load one data source (default: the active one) — sources are never mixed in one analysis."""
    source = source or get_active_source(session)
    companies = session.scalars(select(Company).where(Company.data_source == source)).all()
    stmts = session.scalars(select(FinancialStatement).join(Company)
                            .where(Company.data_source == source)).all()

    labels: dict[str, set[tuple[int, int]]] = {f: set() for f in FREQUENCIES}
    for s in stmts:
        labels[s.period_type].add((s.fiscal_year, s.fiscal_quarter))
    periods: dict[str, list[str]] = {}
    keys: dict[str, list[tuple[int, int]]] = {}
    for f in FREQUENCIES:
        keys[f] = sorted(labels[f])
        periods[f] = [period_label(y, q) for (y, q) in keys[f]]

    by_company: dict[str, dict[str, dict[tuple[int, int], FinancialStatement]]] = {}
    period_meta: dict[str, dict[str, dict]] = {f: {} for f in FREQUENCIES}
    for s in stmts:
        by_company.setdefault(s.company_code, {f: {} for f in FREQUENCIES})[s.period_type][(s.fiscal_year, s.fiscal_quarter)] = s
        lbl = period_label(s.fiscal_year, s.fiscal_quarter)
        meta = period_meta[s.period_type].setdefault(lbl, {"label": lbl, "period_end": s.period_end,
                                                          "announce_date": s.announce_date})
        if s.announce_date and (meta["announce_date"] is None or s.announce_date > meta["announce_date"]):
            meta["announce_date"] = s.announce_date

    out: dict[str, CompanyData] = {}
    for c in companies:
        rows: dict[str, list[dict]] = {}
        for f in FREQUENCIES:
            aligned = []
            for (y, q) in keys[f]:
                s = by_company.get(c.code, {}).get(f, {}).get((y, q))
                lbl = period_label(y, q)
                if s is None:
                    aligned.append({"label": lbl, "_absent": True})
                    continue
                r = {k: getattr(s, k) for k in RAW_FIELDS}
                r.update({
                    "label": lbl, "fiscal_year": y, "fiscal_quarter": q,
                    "period_end": s.period_end.isoformat() if s.period_end else None,
                    "announce_date": s.announce_date.isoformat() if s.announce_date else None,
                    "data_source": s.data_source, "is_simulated": s.is_simulated,
                })
                aligned.append(r)
            rows[f] = aligned
        cd = CompanyData(c.code, c.name, c.industry, c.market, c.description, c.is_simulated, c.data_source, rows)
        cd.metrics = {f: compute_metrics(rows[f], f) for f in FREQUENCIES}
        out[c.code] = cd

    return Dataset(out, periods, {f: list(period_meta[f].values()) for f in FREQUENCIES}, source)


# ---------------------------------------------------------------------- process-wide cache
_lock = threading.Lock()
_dataset: Dataset | None = None
_token: tuple | None = None


def _version_token(session: Session) -> tuple:
    """Cheap fingerprint of what the dataset depends on: the active source and the latest data import.

    Lets the API pick up imports run from the command line (a separate process) without a restart.
    """
    row = session.get(AppSetting, "dataset")
    last_sync = session.scalar(select(func.max(DataSyncLog.id)))
    return (dict(row.value) if row else {}).get("source"), last_sync


def get_dataset(session: Session | None = None) -> Dataset:
    from app.db import SessionLocal

    with _lock:
        if session is None:
            with SessionLocal() as s:
                return _get(s)
        return _get(session)


def _get(session: Session) -> Dataset:
    global _dataset, _token
    token = _version_token(session)
    if _dataset is None or token != _token:
        _dataset = build_dataset(session)
        _token = token
    return _dataset


def invalidate_dataset() -> None:
    global _dataset
    with _lock:
        _dataset = None
