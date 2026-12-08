"""Statistics used by the research experiments (scipy). Results always carry the sample size."""

from __future__ import annotations

import math

import numpy as np
from scipy import stats as sps


def _clean(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None
             and not (isinstance(a, float) and math.isnan(a)) and not (isinstance(b, float) and math.isnan(b))]
    return [a for a, _ in pairs], [b for _, b in pairs]


def spearman(x, y) -> dict:
    a, b = _clean(x, y)
    n = len(a)
    if n < 5 or len(set(a)) < 2 or len(set(b)) < 2:
        return {"rho": None, "p_value": None, "n": n, "note": "樣本少於 5 或數值沒有變化，無法計算"}
    r = sps.spearmanr(a, b)
    return {"rho": round(float(r.statistic), 4), "p_value": float(r.pvalue), "n": n,
            "test": "Spearman 等級相關（雙尾 t 近似檢定）"}


def kendall(x, y) -> dict:
    a, b = _clean(x, y)
    n = len(a)
    if n < 5 or len(set(a)) < 2 or len(set(b)) < 2:
        return {"tau": None, "p_value": None, "n": n}
    r = sps.kendalltau(a, b)
    return {"tau": round(float(r.statistic), 4), "p_value": float(r.pvalue), "n": n}


def describe(values) -> dict:
    v = [x for x in values if x is not None]
    if not v:
        return {"n": 0, "mean": None, "median": None, "std": None, "min": None, "max": None}
    arr = np.array(v, dtype=float)
    return {"n": len(v), "mean": round(float(arr.mean()), 4), "median": round(float(np.median(arr)), 4),
            "std": round(float(arr.std(ddof=1)), 4) if len(v) > 1 else None,
            "min": round(float(arr.min()), 4), "max": round(float(arr.max()), 4)}


def kruskal(groups: dict[str, list[float]]) -> dict:
    gs = {k: [x for x in v if x is not None] for k, v in groups.items()}
    usable = [v for v in gs.values() if len(v) >= 3]
    if len(usable) < 2:
        return {"statistic": None, "p_value": None, "note": "每組至少需 3 個樣本"}
    try:
        r = sps.kruskal(*usable)
    except ValueError as e:  # all values identical
        return {"statistic": None, "p_value": None, "note": str(e)}
    return {"statistic": round(float(r.statistic), 4), "p_value": float(r.pvalue),
            "test": "Kruskal–Wallis H 檢定（各組中位數是否相同）", "groups": {k: len(v) for k, v in gs.items()}}


def mannwhitney(a: list[float], b: list[float]) -> dict:
    a = [x for x in a if x is not None]
    b = [x for x in b if x is not None]
    if len(a) < 3 or len(b) < 3:
        return {"statistic": None, "p_value": None, "note": "每組至少需 3 個樣本"}
    r = sps.mannwhitneyu(a, b, alternative="two-sided")
    return {"statistic": round(float(r.statistic), 4), "p_value": float(r.pvalue),
            "test": "Mann–Whitney U 檢定（雙尾）", "n": [len(a), len(b)]}


def terciles(items: list[dict], key: str) -> dict[str, list[dict]]:
    """Split by score rank into high / mid / low thirds (ties stay together by sort order on code)."""
    xs = sorted([r for r in items if r.get(key) is not None], key=lambda r: (-r[key], r["code"]))
    n = len(xs)
    if n < 3:
        return {"high": xs, "mid": [], "low": []}
    a, b = round(n / 3), round(2 * n / 3)
    return {"high": xs[:a], "mid": xs[a:b], "low": xs[b:]}


def jaccard(a: set, b: set) -> float | None:
    u = a | b
    return None if not u else round(len(a & b) / len(u), 4)
