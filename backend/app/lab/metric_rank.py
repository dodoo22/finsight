"""單一財務指標排名基準：依一項已登錄指標的原始數值排序（不經規則門檻評分）。

Baseline key: ``metric:<metric>:<desc|asc>`` (e.g. ``metric:roe:desc``). Values come from the latest annual
report in the dataset it is given — in the Research Lab that is the point-in-time dataset, so only statements
available on the selection date are used (app.lab.pit). Negative values are kept as they are; a company whose
value is missing is left out of the ranking with the reason recorded (never treated as 0).

``score`` is the percentile rank of the raw value within the ranked sample (100 = best in the chosen direction,
ties share the same score). It is only a monotone relabelling of the raw ordering, so it can reuse the existing
top-N, score-weighted allocation, Spearman and tercile code; Spearman / terciles on it equal those on the raw value
(with the sign oriented so that a positive ρ means "better rank → higher later value").
"""

from __future__ import annotations

from app.indicators.dataset import Dataset
from app.indicators.registry import METRICS
from app.lab.selection import SNAPSHOT_METRICS, SelectionRule, cut_count, universe_filter

PREFIX = "metric:"
DEFAULT_TOP_N = 20
# derived indicators only (raw statement lines like 營業收入 rank company size, not financial quality)
CATEGORIES = ("獲利能力", "現金流量", "財務結構", "償債能力", "成長性", "經營效率", "盈餘品質", "評價")
PRESETS = [("roe", "desc", "ROE 單一指標排名"), ("roa", "desc", "ROA 單一指標排名")]
DIRECTION_LABEL = {"desc": "由高至低", "asc": "由低至高"}
LIMITATIONS = [
    "單一指標排名只依一項指標的原始數值排序，不考慮其他財務面向，也不使用規則門檻評分。",
    "使用選股日當時可取得的最新一期年度財報；負值照原值參與排序，不會歸零。",
    "指標無法計算（資料缺漏、分母 ≤ 0 等）的企業不參與排名，原因逐家記錄。",
    "表中的「分數」為原始值在有效樣本中的百分位排名（100 = 排序最前），只用於沿用前 N 名、Spearman 與分組統計；"
    "同值企業同分。",
]


def default_direction(metric: str, research: dict | None = None) -> str:
    """desc | asc | none. Research settings first; otherwise the registry flag, where an undefined preference
    (higher_is_better None) means *no* default direction — never silently "higher is better"."""
    if research and metric in research and research[metric]["direction"] in ("desc", "asc", "none"):
        return research[metric]["direction"]
    hib = METRICS[metric].higher_is_better
    return "none" if hib is None else ("asc" if hib is False else "desc")


def metric_choices(research: dict | None = None) -> list[dict]:
    out = []
    for k, m in METRICS.items():
        if m.category in CATEGORIES and "annual" in m.frequencies:
            out.append({"key": k, "name": m.name, "unit": m.unit, "category": m.category,
                        "default_direction": default_direction(k, research),
                        "higher_is_better": m.higher_is_better})
    return out


def is_key(key) -> bool:
    return isinstance(key, str) and key.startswith(PREFIX)


def make_key(metric: str, direction: str) -> str:
    return f"{PREFIX}{metric}:{direction}"


def parse(key: str) -> tuple[str, str]:
    parts = key[len(PREFIX):].split(":") if is_key(key) else []
    if len(parts) != 2:
        raise ValueError("單一指標排名的格式應為 metric:<指標>:<desc|asc>")
    metric, direction = parts
    m = METRICS.get(metric)
    if m is None or m.category not in CATEGORIES or "annual" not in m.frequencies:
        raise ValueError(f"不支援以「{metric}」做單一指標排名")
    if direction not in DIRECTION_LABEL:
        raise ValueError("排序方向需為 desc（由高至低）或 asc（由低至高）")
    return metric, direction


def name(key: str) -> str:
    metric, direction = parse(key)
    for k, d, n in PRESETS:
        if (k, d) == (metric, direction):
            return n
    return f"{METRICS[metric].name} 單一指標排名（{DIRECTION_LABEL[direction]}）"


def describe(key: str, top_n: int, rule: SelectionRule | None = None) -> str:
    metric, direction = parse(key)
    take = (f"前 {rule.top_pct or 20:g}%（家數＝⌈X% × 有值家數⌉）" if rule is not None and rule.mode == "top_pct"
            else f"前 {top_n} 名")
    return f"依 {METRICS[metric].name} 原始數值{DIRECTION_LABEL[direction]}排序，取{take}（缺值企業不參與排名）"


def baselines() -> list[dict]:
    return [{"key": make_key(k, d), "name": n, "kind": "metric_rank", "metric": k, "direction": d,
             "limitations": LIMITATIONS} for k, d, n in PRESETS]


def rescore(rows: list[dict], direction: str) -> list[dict]:
    """(Re)assign percentile scores and ranks over the rows that have a value; rows without one go last."""
    valid = [r for r in rows if r["metric_value"] is not None]
    sign = -1 if direction == "desc" else 1
    valid.sort(key=lambda r: (sign * r["metric_value"], r["code"]))
    n = len(valid)
    # average rank for ties -> identical values get identical scores
    k = 0
    while k < n:
        j = k
        while j + 1 < n and valid[j + 1]["metric_value"] == valid[k]["metric_value"]:
            j += 1
        avg = (k + j) / 2
        for t in range(k, j + 1):
            valid[t]["score"] = round(100.0 * (n - 1 - avg) / (n - 1), 4) if n > 1 else 100.0
        k = j + 1
    rest = sorted([r for r in rows if r["metric_value"] is None], key=lambda r: r["code"])
    for r in rest:
        r["score"] = None
    out = valid + rest
    for i, r in enumerate(out, start=1):
        r["rank"] = i
    return out


def score_metric(ds: Dataset, key: str, industries=None, markets=None, codes=None) -> list[dict]:
    metric, direction = parse(key)
    i = ds.latest_index("annual")
    period = ds.label_at("annual", i)
    rows = []
    base = sorted(ds.companies) if codes is None else sorted(c for c in codes if c in ds.companies)
    for c in universe_filter(ds, base, industries, markets):
        co = ds.companies[c]
        p = ds.point(c, metric, "annual", i)
        ok = p.value is not None
        snap = {m: (None if (v := ds.point(c, m, "annual", i).value) is None else round(v, 4)) for m in SNAPSHOT_METRICS}
        rows.append({"code": c, "name": co.name, "industry": co.industry, "market": co.market,
                     "classification": "full" if ok else "insufficient", "hard_status": "pass" if ok else "missing",
                     "metric": metric, "metric_value": None if p.value is None else round(p.value, 6),
                     "metric_period": period, "missing_reason": None if ok else (p.reason or "資料不足"),
                     "missing_code": None if ok else (p.code or "missing_input"),
                     "score": None, "f_score": None, "conditions": {}, "metrics": snap})
    return rescore(rows, direction)


def select_top(rows: list[dict], top_n: int | None, rule: SelectionRule | None = None) -> list[dict]:
    """First N (or X %, rule.mode == "top_pct") of the ranked rows that have a value. Other modes keep the
    original behaviour: top N with DEFAULT_TOP_N."""
    valid = [r for r in rows if r["metric_value"] is not None]
    if rule is not None and rule.mode == "top_pct":
        return valid[: cut_count(len(valid), rule)]
    return valid[: max(1, top_n or DEFAULT_TOP_N)]


def report(rows: list[dict], key: str, limit: int = 300) -> dict:
    metric, direction = parse(key)
    m = METRICS[metric]
    missing = [r for r in rows if r["metric_value"] is None]
    reasons: dict[str, int] = {}
    for r in missing:
        reasons[r["missing_reason"]] = reasons.get(r["missing_reason"], 0) + 1
    vals = [r["metric_value"] for r in rows if r["metric_value"] is not None]
    return {"key": key, "metric": metric, "metric_name": m.name, "unit": m.unit, "direction": direction,
            "direction_label": DIRECTION_LABEL[direction], "formula": m.formula,
            "period": rows[0]["metric_period"] if rows else None, "universe": len(rows), "ranked": len(vals),
            "negative": sum(v < 0 for v in vals), "missing": len(missing),
            "missing_reasons": [{"reason": k, "count": v} for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])][:20],
            "missing_companies": [{"code": r["code"], "name": r["name"], "reason": r["missing_reason"]} for r in missing][:limit]}
