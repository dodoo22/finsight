"""Build tiny, hand-checkable datasets for unit tests (no database)."""

from __future__ import annotations

from app.indicators.dataset import CompanyData, Dataset, compute_metrics
from app.models import RAW_FIELDS


def row(year: int, quarter: int = 0, **values) -> dict:
    r = {k: None for k in RAW_FIELDS}
    r.update(values)
    r.update({"label": str(year) if quarter == 0 else f"{year}Q{quarter}", "fiscal_year": year,
              "fiscal_quarter": quarter, "period_end": None, "announce_date": None,
              "data_source": "test", "is_simulated": True})
    return r


def make_dataset(spec: dict[str, dict], years: list[int], quarters: list[str] | None = None) -> Dataset:
    """spec: code -> {"industry": str, "annual": {year: {field: value}}, "quarterly": {label: {...}}}"""
    companies = {}
    for code, s in spec.items():
        annual = []
        for y in years:
            vals = s.get("annual", {}).get(y)
            annual.append(row(y, **vals) if vals is not None else {"label": str(y), "_absent": True})
        quarterly = []
        for lbl in quarters or []:
            vals = s.get("quarterly", {}).get(lbl)
            y, q = int(lbl[:4]), int(lbl[-1])
            quarterly.append(row(y, q, **vals) if vals is not None else {"label": lbl, "_absent": True})
        cd = CompanyData(code, s.get("name", code), s.get("industry", "測試業"), s.get("market", "上市"), "",
                         True, "test", {"annual": annual, "quarterly": quarterly})
        cd.metrics = {"annual": compute_metrics(annual, "annual"), "quarterly": compute_metrics(quarterly, "quarterly")}
        companies[code] = cd
    return Dataset(companies, {"annual": [str(y) for y in years], "quarterly": quarters or []},
                   {"annual": [], "quarterly": []})


def strategy(*children, logic="AND", scoring=None, universe=None) -> dict:
    d = {"root": {"kind": "group", "id": "root", "logic": logic, "children": list(children)}}
    if scoring:
        d["scoring"] = scoring
    if universe:
        d["universe"] = universe
    return d


def cmp(cid, metric, op, value, type_="hard", weight=1, **left):
    return {"kind": "compare", "id": cid, "type": type_, "weight": weight,
            "left": {"type": "metric", "metric": metric, **left}, "operator": op,
            "right": {"type": "constant", "value": value}}
