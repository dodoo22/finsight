"""Data quality report and missing-data experiments.

The artificial-missingness experiment hides *condition results* in memory for companies whose data is complete
and re-scores them; the stored statements are never modified.
"""

from __future__ import annotations

import copy
import math

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.indicators.dataset import Dataset
from app.indicators.registry import METRICS
from app.lab import market, stats
from app.lab.selection import score_strategy
from app.models import DataSyncLog
from app.rules.schema import StrategyDefinition

COMPLETENESS_METRICS = ["revenue", "net_income", "gross_margin", "operating_margin", "roe", "roa", "debt_ratio",
                        "current_ratio", "operating_cash_flow", "free_cash_flow", "eps", "revenue_growth"]
ANOMALY_Z = 8.0


def report(ds: Dataset, session: Session, years: int = 5) -> dict:
    last = session.scalars(select(DataSyncLog).where(DataSyncLog.source == ds.source)
                           .order_by(DataSyncLog.id.desc()).limit(1)).first()
    sync_count = session.scalar(select(func.count()).select_from(DataSyncLog).where(DataSyncLog.source == ds.source))
    industries: dict[str, int] = {}
    for c in ds.companies.values():
        industries[c.industry] = industries.get(c.industry, 0) + 1
    ann = ds.periods["annual"]
    span = list(range(max(0, len(ann) - years), len(ann)))
    codes = sorted(ds.companies)

    # metric missing rates (annual, last `years` years) and why
    metric_rows = []
    for key, m in METRICS.items():
        if "annual" not in m.frequencies:
            continue
        tot = miss = 0
        reasons: dict[str, int] = {}
        latest_miss = 0
        for c in codes:
            for i in span:
                p = ds.point(c, key, "annual", i)
                tot += 1
                if p.value is None:
                    miss += 1
                    reasons[p.code or "unknown"] = reasons.get(p.code or "unknown", 0) + 1
                    if i == span[-1]:
                        latest_miss += 1
        metric_rows.append({"metric": key, "name": m.name, "missing_rate": round(miss / tot, 4) if tot else None,
                            "latest_missing_rate": round(latest_miss / len(codes), 4) if codes else None,
                            "reasons": reasons})
    metric_rows.sort(key=lambda r: -(r["missing_rate"] or 0))

    # per-company completeness over key metrics × years
    comp = []
    for c in codes:
        have = sum(ds.point(c, k, "annual", i).value is not None for k in COMPLETENESS_METRICS for i in span)
        total = len(COMPLETENESS_METRICS) * len(span)
        co = ds.companies[c]
        comp.append({"code": c, "name": co.name, "industry": co.industry, "completeness": round(have / total, 4),
                     "has_prices": bool(market.prices(c))})
    hist = [{"range": [k / 10, (k + 1) / 10], "n": sum(1 for x in comp if k / 10 <= x["completeness"] < (k + 1) / 10
                                                          or (k == 9 and x["completeness"] == 1.0))} for k in range(10)]

    # anomalies in the latest annual values (robust z-score), and values that could not be computed
    anomalies = []
    i = span[-1]
    for key in COMPLETENESS_METRICS + ["interest_coverage", "pe", "pb", "dividend_yield", "ocf_to_net_income"]:
        if key not in METRICS:
            continue
        vals = {c: ds.point(c, key, "annual", i).value for c in codes}
        v = np.array([x for x in vals.values() if x is not None], dtype=float)
        if len(v) < 20:
            continue
        med = float(np.median(v))
        mad = float(np.median(np.abs(v - med))) * 1.4826
        if mad == 0:
            continue
        for c, x in vals.items():
            if x is not None and abs(x - med) / mad > ANOMALY_Z:
                anomalies.append({"code": c, "name": ds.companies[c].name, "metric": key, "name_metric": METRICS[key].name,
                                  "value": round(x, 4), "median": round(med, 4), "robust_z": round(abs(x - med) / mad, 1)})
    anomalies.sort(key=lambda a: -a["robust_z"])
    invalid = []
    for key in COMPLETENESS_METRICS:
        n = sum(1 for c in codes if ds.point(c, key, "annual", i).code == "invalid_denominator")
        if n:
            invalid.append({"metric": key, "name": METRICS[key].name, "count": n})

    no_prices = [x for x in comp if not x["has_prices"]]
    return {
        "source": ds.source, "source_label": ds.summary()["source_label"],
        "last_sync": None if last is None else {"finished_at": last.finished_at.isoformat() if last.finished_at else None,
                                                "status": last.status, "message": last.message},
        "sync_count": sync_count, "company_count": len(codes),
        "industries": [{"industry": k, "count": v} for k, v in sorted(industries.items(), key=lambda kv: (-kv[1], kv[0]))],
        "periods": {"annual": [ann[0], ann[-1]] if ann else None,
                    "quarterly": [ds.periods["quarterly"][0], ds.periods["quarterly"][-1]] if ds.periods["quarterly"] else None,
                    "window_years": [ann[k] for k in span]},
        "metrics": metric_rows, "completeness": {"histogram": hist, "lowest": sorted(comp, key=lambda x: x["completeness"])[:50],
                                                  "mean": stats.describe([x["completeness"] for x in comp])},
        "anomalies": anomalies[:100], "anomaly_rule": f"最新年度值與中位數的差距超過 {ANOMALY_Z:g} 倍 MAD（穩健 z 分數）",
        "invalid": invalid, "without_prices": [{"code": x["code"], "name": x["name"]} for x in no_prices][:100],
        "without_prices_count": len(no_prices),
        "limitations": ["存活者偏誤：只包含 FinMind 目前列出的上市櫃公司，已下市企業不在資料中。",
                        "金融保險業未匯入（財報格式不同）。", "財報公告日未知，研究時採法定申報期限的保守假設。"],
    }


# ---------------------------------------------------------------------- missing-data handling
METHODS = {
    "zero": "缺失條件視為 0 分（分母含全部權重）",
    "available": "只計入有資料的條件（目前系統的做法）",
    "coverage": "依資料覆蓋率向全體平均收縮：覆蓋率 × 可得分數 ＋（1 − 覆蓋率）× 全體平均分數",
    "interval_low": "分數區間下限（缺失視為未達標；數值與「視為 0 分」相同）",
    "interval_high": "分數區間上限（缺失視為達標）",
}


def _method_scores(mat: np.ndarray, w: np.ndarray) -> dict[str, np.ndarray]:
    have = ~np.isnan(mat)
    num = np.where(have, mat, 0) @ w
    den_av = have.astype(float) @ w
    tot = w.sum()
    with np.errstate(invalid="ignore", divide="ignore"):
        available = np.where(den_av > 0, 100 * num / den_av, np.nan)
    cov = den_av / tot
    mean = float(np.nanmean(available)) if np.any(~np.isnan(available)) else np.nan
    # note: available × coverage would equal the "zero" method exactly; shrinking toward the mean is a distinct choice
    return {"zero": 100 * num / tot, "available": available, "coverage": cov * available + (1 - cov) * mean,
            "interval_low": 100 * num / tot, "interval_high": 100 * (num + (~have).astype(float) @ w) / tot}


def _rank(codes: list[str], sc: np.ndarray) -> list[str]:
    idx = [k for k in range(len(codes)) if not math.isnan(sc[k])]
    idx.sort(key=lambda k: (-sc[k], codes[k]))
    return [codes[k] for k in idx]


def missing_experiment(ds: Dataset, definition: dict, cfg: dict, industries=None, markets=None,
                       progress=None, check=None) -> dict:
    d = copy.deepcopy(definition)
    d.setdefault("scoring", {})["soft_mode"] = d.get("scoring", {}).get("soft_mode", "linear")
    sd = StrategyDefinition.model_validate(d)
    rows = [r for r in score_strategy(ds, sd, industries, markets) if r["classification"] in ("full", "partial")]
    from app.rules.engine import RuleEngine
    engine = RuleEngine(ds, sd)
    soft = [c for c in engine.conditions if c.type == "soft"]
    if not soft:
        raise ValueError("缺失資料處理比較需要至少一個軟性條件。")
    ids = [c.id for c in soft]
    w = np.array([c.weight for c in soft], dtype=float)
    codes = [r["code"] for r in rows]
    names = {r["code"]: r["name"] for r in rows}
    mat = np.full((len(rows), len(ids)), np.nan)
    for i, r in enumerate(rows):
        for j, cid in enumerate(ids):
            c = r["conditions"][cid]
            if c["status"] != "missing" and c["satisfaction"] is not None:
                mat[i, j] = c["satisfaction"]
    top_n = int(cfg.get("top_n") or 10)
    sc = _method_scores(mat, w)
    ranks = {m: _rank(codes, s) for m, s in sc.items()}
    base = ranks["available"]
    pos = {m: {c: k + 1 for k, c in enumerate(r)} for m, r in ranks.items()}
    comparison = []
    for m in ("zero", "coverage", "interval_low", "interval_high"):
        common = [c for c in base if c in pos[m]]
        comparison.append({"method": m, "label": METHODS[m],
                           "spearman_vs_available": stats.spearman([pos["available"][c] for c in common],
                                                                   [pos[m][c] for c in common])["rho"],
                           "top_overlap": round(len(set(base[:top_n]) & set(ranks[m][:top_n])) / max(1, top_n), 4)})
    have_missing = [i for i in range(len(codes)) if np.isnan(mat[i]).any()]
    companies = []
    for i in sorted(range(len(codes)), key=lambda k: pos["available"].get(codes[k], 1e9))[:200]:
        c = codes[i]
        companies.append({"code": c, "name": names[c], "missing": int(np.isnan(mat[i]).sum()),
                          **{m: (None if math.isnan(sc[m][i]) else round(float(sc[m][i]), 3)) for m in sc},
                          **{f"rank_{m}": pos[m].get(c) for m in sc}})

    # artificial missingness on complete companies
    complete = [i for i in range(len(codes)) if not np.isnan(mat[i]).any()]
    rates = [float(x) for x in (cfg.get("rates") or [0.1, 0.2, 0.3])]
    reps = int(cfg.get("repetitions") or 20)
    seed = int(cfg.get("seed", 7))
    rng = np.random.default_rng(seed)
    art = []
    if len(complete) >= 5:
        sub = mat[complete]
        sub_codes = [codes[i] for i in complete]
        truth = 100 * (sub @ w) / w.sum()
        true_rank = _rank(sub_codes, truth)
        tpos = {c: k + 1 for k, c in enumerate(true_rank)}
        for rate in rates:
            if check:
                check()
            if progress:
                progress(f"人工缺失 {rate:.0%}")
            acc = {m: {"spearman": [], "top_overlap": [], "mae_score": []} for m in ("zero", "available", "coverage")}
            width = []
            for _ in range(reps):
                mask = rng.random(sub.shape) < rate
                m2 = np.where(mask, np.nan, sub)
                s2 = _method_scores(m2, w)
                width.append(float(np.nanmean(s2["interval_high"] - s2["interval_low"])))
                for m in acc:
                    r = _rank(sub_codes, s2[m])
                    p2 = {c: k + 1 for k, c in enumerate(r)}
                    common = [c for c in true_rank if c in p2]
                    acc[m]["spearman"].append(stats.spearman([tpos[c] for c in common], [p2[c] for c in common])["rho"])
                    acc[m]["top_overlap"].append(len(set(true_rank[:top_n]) & set(r[:top_n])) / max(1, min(top_n, len(r))))
                    acc[m]["mae_score"].append(float(np.nanmean(np.abs(s2[m] - truth))))
            art.append({"rate": rate, "methods": {m: {k: stats.describe(v)["mean"] for k, v in a.items()} for m, a in acc.items()},
                        "interval_width": round(float(np.mean(width)), 4)})
    return {"population": len(codes), "with_missing": len(have_missing), "complete": len(complete),
            "methods": METHODS, "comparison": comparison, "companies": companies,
            "artificial": {"rates": rates, "repetitions": reps, "seed": seed, "results": art,
                           "note": ("在資料完整的企業中，以亂數隱藏軟性條件結果（不修改原始財報），再與完整資料的排名比較。"
                                    if len(complete) >= 5 else "資料完整的企業少於 5 家，無法進行人工缺失實驗。")}}
