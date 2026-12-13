"""Industry study (產業研究模式): several strategies / indicators × research industries × periods.

Design (see docs/RESEARCH_LAB.md, 「產業研究」)
---------------------------------------------
* Every period is scored once on the point-in-time dataset (only statements available on the selection date);
  each strategy / indicator is computed once per period over the union of the selected industries, then split by
  research industry. Rankings, percentiles, quintiles, common samples and coverage are always computed **within one
  industry and one period** — industries are never pooled into one ranking.
* An *item* is a rule strategy (value = score 0–100), the Piotroski baseline (value = F-Score 0–9) or an indicator
  (value = raw indicator value). Missing / not applicable values are left out with their reason, never 0;
  negative values are kept.
* Targets (observed after selection): next fiscal year ROE and ROA (the annual report of the fiscal year after the
  one used for selection, if it was out by the end of the observation period) and the stock's total return over
  the observation period (unadjusted closes + cash dividends, ex-dividend booking).
* Full-sample effectiveness: Spearman ρ of the raw value with each target on (a) each item's own valid sample and
  (b) the common valid sample of that industry, period **and target**. For items with a direction the
  direction-adjusted ρ (sign flipped for ``asc``) is also given; ``none`` / ``range`` items only get the raw ρ.
* Quintiles: tie-preserving groups on the raw value (Q1 = lowest), see stats.quantile_groups.
* Portfolios: every item has its own selection spec (``metric_config``: full / pass / threshold / top N / top X % /
  range / none). Comparison mode "default" (A) uses each item's own spec, so items may select different numbers;
  mode "unified" (B) replaces the cut-off of rankable items by the experiment's Top N / Top X % while keeping
  required conditions, validity limits and explicit ranges (``metric_config.unified_override``); items that cannot
  be ranked keep out of the portfolio, with the reason. With the common-sample option every item draws from the
  companies that *every selecting item can evaluate* (not those passing every item's rule); in mode B every item
  then takes the same number. A shortfall is reported, never filled. The industry benchmark is a self-built
  equal-weight buy-and-hold of the industry's companies (not an official index).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.indicators.dataset import Dataset
from app.lab import market, portfolio, stats
from app.lab.pit import DEADLINE_NOTE, available_on, pit_dataset
from app.lab.research_industry import LIMITATIONS as CLASS_LIMITATIONS, info as industry_info
from app.lab.metric_config import describe_selection
from app.lab.selection import PCT_RULE, SelectionRule, cut_count, is_complete, score_piotroski, score_strategy
from app.rules.schema import StrategyDefinition, iter_conditions

TARGETS = [("roe_next", "次年 ROE", "percent"), ("roa_next", "次年 ROA", "percent"), ("return_pct", "後續報酬", "percent")]
MIN_SPEARMAN_N = 10
QUINTILES = 5
TIE_RULE = {"rules": "評分由高至低，同分依股票代號由小到大", "piotroski": "F-Score 由高至低，同分依股票代號由小到大",
            "desc": "指標原始值由高至低，同值依股票代號由小到大", "asc": "指標原始值由低至高，同值依股票代號由小到大",
            "range": "區間內企業全部入選，依股票代號列出"}
LIMITATIONS = [
    DEADLINE_NOTE,
    *CLASS_LIMITATIONS,
    "次年 ROE／ROA 的會計期間（選股年度的下一個完整年度）與選股日之後的觀察期間部分重疊，且部分期間在選股日前已經開始"
    "（例：2023/07/01 選股使用 2022 年報，次年為 2023 年度，1–6 月已發生、第一季財報已公告）；因此它是後續財務表現的觀察值，"
    "不是完全未來的預測目標。",
    "存活者偏誤：企業清單來自 FinMind 目前的上市櫃公司，已下市企業不在樣本中。",
    "股價為未還原收盤價；現金股利於除息日入帳、股票股利於除權日增加股數；分割、減資、現金增資未調整，"
    "偵測到疑似企業行動或極端報酬時逐筆標示（不刪除）。",
    "多重比較：本研究同時檢定許多產業 × 期間 × 指標 × 目標，p-value 為探索性結果；另提供 Benjamini–Hochberg 校正後的 q 值，"
    "原始 p-value 保留。",
    "研究期間若曾用於先前的探索分析，結果不是獨立的樣本外驗證。",
    "相關係數或平均分數較高不代表策略適合該產業；樣本數小時結果不穩定。",
]


@dataclass
class Item:
    key: str
    name: str
    kind: str                     # rules | piotroski | metric
    definition: object = None     # StrategyDefinition for rules
    metric: str | None = None
    direction: str = "desc"       # rules / piotroski: desc (score); metric: desc | asc | none (legacy: range)
    range: list | None = None     # legacy (direction "range"); new items keep the range in the selection spec
    strategy_id: int | None = None
    version: int | None = None
    data_status: str = "supported"
    unsupported_reason: str | None = None
    selection: dict | None = None          # spec actually used in this experiment (None = no portfolio)
    selection_default: dict | None = None  # the item's saved default spec when the experiment ran
    override_note: str | None = None       # why / how mode B changed the spec, or why the item cannot take part
    condition_only: bool = False           # added only for the condition analysis (no selection)

    def __post_init__(self):
        if self.selection is None and self.selection_default is None and not self.condition_only:
            # legacy construction (direction + range only): the old behaviour, range → every company inside it
            if self.kind == "metric" and self.direction == "range" and self.range:
                self.selection = {"mode": "range", "range": list(self.range)}
            elif self.kind != "metric" or self.direction in ("desc", "asc"):
                self.selection = {"mode": "top_pct", "top_pct": 20.0}

    @property
    def sign(self) -> int | None:
        if self.kind != "metric":
            return 1
        return {"desc": 1, "asc": -1}.get(self.direction)

    @property
    def selects(self) -> bool:
        return self.data_status == "supported" and bool(self.selection) and self.selection.get("mode") != "none"

    def label(self, spec: dict | None) -> str | None:
        return describe_selection(self.kind, self.direction, spec) if spec else None

    @property
    def overridden(self) -> bool:
        """本次使用的選股規則與項目預設不同（不選股與「不選股」預設視為相同）。"""
        if not self.selection_default:
            return False
        used = self.selection if self.selects else {"mode": "none"}
        default = self.selection_default if self.selection_default.get("mode") != "none" else {"mode": "none"}
        return used != default

    def public(self) -> dict:
        return {"key": self.key, "name": self.name, "kind": self.kind, "metric": self.metric, "direction": self.direction,
                "range": self.range, "strategy_id": self.strategy_id, "version": self.version,
                "data_status": self.data_status, "unsupported_reason": self.unsupported_reason,
                "selects": self.selects, "selection": self.selection, "selection_default": self.selection_default,
                "selection_label": self.label(self.selection) if self.selects else "不參與投資組合",
                "selection_default_label": self.label(self.selection_default),
                "overridden": self.overridden,
                "override_note": self.override_note, "condition_only": self.condition_only}


@dataclass
class StudyParams:
    industries: list[str]
    codes: dict[str, list[str]]                 # research industry -> company codes
    periods: list[tuple[date, date]]
    items: dict[str, Item]
    per_industry: dict[str, list[str]]          # research industry -> item keys (deduplicated)
    selection: SelectionRule | None = None      # legacy: one rule for every item (= unified mode with that rule)
    unified: dict | None = None                 # mode B: {"mode": "top_n" | "top_pct", "top_n" | "top_pct": …}
    common_sample: bool = True
    capital: float = 1_000_000
    include_fees: bool = True
    include_dividends: bool = True
    rf_pct: float = 1.5
    methods: dict = field(default_factory=lambda: {"full_sample": True, "quintiles": True, "portfolio": True})
    conditions_item: str | None = None
    min_selected: int = 5

    def __post_init__(self):
        if self.unified is None and self.selection is not None and self.selection.mode in ("top_n", "top_pct"):
            m = self.selection.mode
            self.unified = {"mode": m, m: self.selection.top_n if m == "top_n" else self.selection.top_pct}
        if self.unified:  # legacy params: apply the unified cut-off to items still on the legacy default
            from app.lab.metric_config import unified_override
            for it in self.items.values():
                if it.selection_default is None and it.selection is not None and it.direction != "range":
                    it.selection, it.override_note = unified_override(it.kind, it.direction, it.selection, self.unified)

    def rule(self) -> SelectionRule:
        u = self.unified or {"mode": "top_pct", "top_pct": 20}
        return SelectionRule(mode=u["mode"], top_n=u.get("top_n"), top_pct=u.get("top_pct"))


# ------------------------------------------------------------------ per-period computation
def _next_fy(full: Dataset, base_fy: str, end: date) -> int | None:
    labels = full.periods["annual"]
    if base_fy not in labels:
        return None
    b = labels.index(base_fy)
    if b + 1 < len(labels) and available_on(int(labels[b + 1]), 0) <= end:
        return b + 1
    return None


def _item_values(pds: Dataset, item: Item, codes: list[str]) -> dict[str, dict]:
    """code -> {value, evaluable, eligible, reason, extra} for one item over `codes`."""
    out: dict[str, dict] = {}
    if item.data_status != "supported":
        for c in codes:
            out[c] = {"value": None, "evaluable": False, "eligible": False, "reason": item.unsupported_reason or "資料尚未支援"}
        return out
    if item.kind == "metric":
        i = pds.latest_index("annual")
        for c in codes:
            p = pds.point(c, item.metric, "annual", i)
            v = p.value
            out[c] = {"value": v, "evaluable": v is not None, "eligible": v is not None,
                      "reason": None if v is not None else (p.reason or "資料不足")}
        return out
    if item.kind == "piotroski":
        for r in score_piotroski(pds, codes=set(codes)):
            ok = r["f_score"] is not None
            out[r["code"]] = {"value": r["f_score"], "evaluable": ok, "eligible": ok,
                              "reason": None if ok else f"九項訊號只有 {r['signals_available']} 項有資料"}
        return out
    require_complete = bool((item.selection or item.selection_default or {}).get("require_complete"))
    for r in score_strategy(pds, item.definition, codes=set(codes)):
        ok = r["score"] is not None and r["classification"] != "insufficient" and (is_complete(r) or not require_complete)
        reason = None
        if not ok:
            if r["classification"] == "insufficient":
                reason = "硬性條件資料不足，無法判定"
            elif r["score"] is None:
                reason = "沒有可評估的軟性條件"
            else:
                miss = [c.get("label") or cid for cid, c in r["conditions"].items() if c["status"] == "missing"]
                reason = "有條件無法評估：" + "、".join(miss[:5])
        out[r["code"]] = {"value": r["score"], "evaluable": ok,
                          "eligible": ok and r["classification"] in ("full", "partial"),
                          "reason": reason, "classification": r["classification"], "points": r["passed"],
                          "conditions": r["conditions"]}
    for c in codes:
        out.setdefault(c, {"value": None, "evaluable": False, "eligible": False, "reason": "不在策略適用範圍"})
    return out


def _targets(full: Dataset, codes: list[str], next_fy: int | None, start: date, end: date, include_dividends: bool,
             cache: dict) -> dict[str, dict]:
    out = {}
    for c in codes:
        ck = (c, start, end, include_dividends)
        if ck not in cache:
            cache[ck] = portfolio.stock_return(c, start, end, include_dividends)
        sr = cache[ck]
        out[c] = {"roe_next": full.point(c, "roe", "annual", next_fy).value if next_fy is not None else None,
                  "roa_next": full.point(c, "roa", "annual", next_fy).value if next_fy is not None else None,
                  "return_pct": sr["return_pct"], "return_reason": sr.get("reason"), "flags": sr.get("flags", [])}
    return out


def _rho(xs: list, ys: list, sign: int | None) -> dict:
    r = stats.spearman(xs, ys)
    if r["rho"] is not None and r["n"] < MIN_SPEARMAN_N:
        r = {**r, "rho": None, "p_value": None, "note": f"有效配對 {r['n']} 組，少於 {MIN_SPEARMAN_N} 組，不計算"}
    r["rho_directed"] = None if (r["rho"] is None or sign is None) else round(sign * r["rho"], 4)
    r["status"] = ("ok" if r["rho"] is not None else
                   "small_sample" if r["n"] < MIN_SPEARMAN_N else "no_variance")
    return r


def _group_stats(rows: list[dict]) -> dict:
    out = {"n": len(rows)}
    for t, _, _ in TARGETS:
        d = stats.describe([r[t] for r in rows])
        out[t] = {"n": d["n"], "mean": d["mean"], "median": d["median"]}
    vals = [r["value"] for r in rows]
    out["value_range"] = [min(vals), max(vals)] if vals else None
    return out


def _quintiles(rows: list[dict]) -> dict:
    q = stats.quantile_groups(rows, "value", QUINTILES)
    groups = [{"group": f"Q{g}", "index": g, **_group_stats(q["groups"][g])} for g in sorted(q["groups"])]
    n = q["n"]
    for g in groups:
        g["share"] = round(g["n"] / n, 4) if n else None
    return {"n": n, "k": QUINTILES, "actual": q["actual"], "note": q.get("note"), "groups": groups}


def _order(item: Item):
    if item.kind == "metric" and item.direction == "asc":
        return lambda r: (r["value"], r["code"])
    if item.kind == "metric" and item.direction not in ("desc", "asc"):
        return lambda r: r["code"]
    return lambda r: (-r["value"], r["code"])


def _select(item: Item, pool: list[dict], n_target: int | None) -> tuple[list[dict], dict]:
    """Apply the item's selection spec to the eligible pool. n_target: the same number for every item (mode B with
    the common sample); otherwise the spec's own cut-off on this pool."""
    spec = item.selection or {}
    mode = spec.get("mode")
    ranked = sorted(pool, key=_order(item))
    if spec.get("range"):
        lo, hi = spec["range"]
        ranked = [r for r in ranked if lo <= r["value"] <= hi]
    info = {"rule": item.label(spec), "target": None, "ties": None, "shortfall": 0}
    if mode == "full":
        return [r for r in ranked if r.get("classification") == "full"], info
    if mode in ("pass", "range"):
        return ranked, info
    if mode == "threshold":
        t = spec["threshold"]
        keep = (lambda v: v <= t) if (item.kind == "metric" and item.direction == "asc") else (lambda v: v >= t)
        return [r for r in ranked if keep(r["value"])], info
    rule = SelectionRule(mode=mode, top_n=spec.get("top_n"), top_pct=spec.get("top_pct"))
    n = n_target if n_target is not None else cut_count(len(ranked), rule)
    chosen = ranked[:n]
    if chosen and len(ranked) > len(chosen):
        v = chosen[-1]["value"]
        tied = [r for r in ranked if r["value"] == v]
        if len(tied) > sum(r["value"] == v for r in chosen):
            info["ties"] = {"value": v, "tied": len(tied), "included": sum(r["value"] == v for r in chosen),
                            "rule": TIE_RULE["rules" if item.kind == "rules" else
                                             item.kind if item.kind == "piotroski" else item.direction]}
    info.update(target=n, shortfall=max(0, n - len(chosen)))
    return chosen, info


def _simulate(codes: list[str], p: StudyParams, start: date, end: date) -> dict:
    sim = portfolio.simulate({c: 1.0 for c in codes}, start, end, p.capital, p.include_fees, p.include_dividends, p.rf_pct)
    return {k: v for k, v in sim.items() if k not in ("positions", "nav")} | {
        "nav": sim.get("nav", []), "excluded": [x for x in sim["positions"] if x.get("excluded")],
        "flags": [{"code": x["code"], "flags": x["flags"]} for x in sim["positions"] if x.get("flags")]}


def _soft_leaves(defn: StrategyDefinition) -> tuple[list, list]:
    soft, hard = [], []
    for c, _ in iter_conditions(defn.root):
        (soft if c.type == "soft" else hard).append(c)
    return soft, hard


def _conditions(item: Item, vals: dict[str, dict], tg: dict[str, dict], codes: list[str]) -> dict:
    """Pass / fail / missing rate of every condition, outcomes of pass vs fail, and the score without it."""
    soft, hard = _soft_leaves(item.definition)
    scored = [c for c in codes if vals[c].get("conditions")]
    base_rows = [{"code": c, "value": vals[c]["value"], **tg[c]} for c in scored if vals[c]["evaluable"]]
    base = {t: _rho([r["value"] for r in base_rows], [r[t] for r in base_rows], 1) for t, _, _ in TARGETS}
    out = []
    for cond in soft + hard:
        st = {"pass": [], "fail": [], "missing": []}
        for c in scored:
            st[vals[c]["conditions"].get(cond.id, {}).get("status", "missing")].append(c)
        n = len(scored)
        row = {"id": cond.id, "label": cond.label or cond.id, "type": cond.type, "n": n,
               "pass_rate": round(len(st["pass"]) / n, 4) if n else None,
               "fail_rate": round(len(st["fail"]) / n, 4) if n else None,
               "missing_rate": round(len(st["missing"]) / n, 4) if n else None}
        for t, _, _ in TARGETS:
            a = [tg[c][t] for c in st["pass"]]
            b = [tg[c][t] for c in st["fail"]]
            row[t] = {"pass_median": stats.describe(a)["median"], "fail_median": stats.describe(b)["median"],
                      "test": stats.mannwhitney(a, b)}
        if cond.type == "soft":
            without = []
            for c in scored:
                cs = vals[c]["conditions"]
                num = den = 0.0
                for o in soft:
                    if o.id == cond.id:
                        continue
                    x = cs.get(o.id) or {}
                    if x.get("status") != "missing" and x.get("satisfaction") is not None:
                        num += o.weight * x["satisfaction"]
                        den += o.weight
                if vals[c]["evaluable"] and den > 0:
                    without.append({"code": c, "value": 100 * num / den, **tg[c]})
            row["without"] = {t: {"rho": _rho([r["value"] for r in without], [r[t] for r in without], 1)["rho"],
                                  "rho_full": base[t]["rho"]} for t, _, _ in TARGETS}
        out.append(row)
    return {"item": item.key, "name": item.name, "n": len(scored), "base": {t: base[t]["rho"] for t, _, _ in TARGETS},
            "conditions": out,
            "note": "「移除後 ρ」＝不計該條件、其餘軟性條件照原權重重新計算分數後的 Spearman ρ；只是敏感度比較，不會修改策略。"}


def run_period(full: Dataset, p: StudyParams, start: date, end: date, cache: dict, check=None) -> dict:
    pds = pit_dataset(full, start)
    base_fy = pds.periods["annual"][-1]
    nfy = _next_fy(full, base_fy, end)
    union = sorted({c for ind in p.industries for c in p.codes.get(ind, []) if c in pds.companies})
    used = sorted({k for ind in p.industries for k in p.per_industry.get(ind, [])})
    values = {}
    for k in used:
        if check:
            check()
        values[k] = _item_values(pds, p.items[k], union)
    tg = _targets(full, union, nfy, start, end, p.include_dividends, cache)
    bench_series, bench_reason = market.benchmark()
    mkt = portfolio.index_series(bench_series, start, end, p.capital, p.rf_pct) if bench_series else \
        {"available": False, "reason": bench_reason}
    mkt = {k: v for k, v in mkt.items() if k != "nav"} | {"label": market.BENCHMARK_LABEL}
    industries = {}
    for ind in p.industries:
        codes = [c for c in p.codes.get(ind, []) if c in pds.companies]
        keys = p.per_industry.get(ind, [])
        industries[ind] = _industry(p, ind, codes, keys, values, tg, start, end, mkt)
    nfy_label = full.periods["annual"][nfy] if nfy is not None else None
    if nfy_label is None:
        note = f"觀察期間結束（{end.isoformat()}）前沒有 {base_fy} 之後的年報可用，次年 ROE／ROA 不計算"
    elif date(int(nfy_label), 1, 1) < start:
        note = (f"次年 ROE／ROA 取 {nfy_label} 年度（{nfy_label}/01/01–{nfy_label}/12/31），選股日 {start.isoformat()} "
                f"時該年度已開始，且期間內的季報部分已公告；為後續觀察值，不是完全未來的預測。")
    else:
        note = f"次年 ROE／ROA 取 {nfy_label} 年度，於選股日之後開始。"
    return {"start": start.isoformat(), "end": end.isoformat(), "base_fy": base_fy, "next_fy": nfy_label,
            "next_fy_note": note,
            "market": mkt, "industries": industries, "_values": values, "_targets": tg}


def _industry(p: StudyParams, ind: str, codes: list[str], keys: list[str], values: dict, tg: dict,
              start: date, end: date, mkt: dict) -> dict:
    n_ind = len(codes)
    items_out = {}
    # common valid sample per target: every analysable item has a value and the target is present
    analysable = [k for k in keys if p.items[k].data_status == "supported"]
    common_base = [c for c in codes if all(values[k][c]["evaluable"] for k in analysable)]
    common = {t: [c for c in common_base if tg[c][t] is not None] for t, _, _ in TARGETS}
    # portfolio common pool: evaluable by every selecting item
    selecting = [k for k in analysable if p.items[k].selects]
    pf_common = [c for c in codes if all(values[k][c]["evaluable"] for k in selecting)]
    n_common_target = cut_count(len(pf_common), p.rule()) if (p.common_sample and p.unified) else None
    selections = {}
    for k in keys:
        it = p.items[k]
        v = values[k]
        rows = [{"code": c, "value": v[c]["value"], **tg[c]} for c in codes if v[c]["evaluable"]]
        reasons: dict[str, int] = {}
        for c in codes:
            if not v[c]["evaluable"]:
                reasons[v[c]["reason"] or "資料不足"] = reasons.get(v[c]["reason"] or "資料不足", 0) + 1
        out = {"key": k, "n_industry": n_ind, "n_valid": len(rows),
               "coverage": round(len(rows) / n_ind, 4) if n_ind else None,
               "missing_reasons": [{"reason": r, "count": n} for r, n in sorted(reasons.items(), key=lambda kv: -kv[1])][:8],
               "status": "unsupported" if it.data_status != "supported" else ("ok" if rows else "no_data")}
        if it.kind == "metric" and it.metric == "revenue_growth":
            out["extreme"] = sum(abs(r["value"]) > 100 for r in rows)
        if rows and p.methods.get("full_sample", True):
            out["own"] = {t: _rho([r["value"] for r in rows], [r[t] for r in rows], it.sign) for t, _, _ in TARGETS}
            out["common"] = {}
            for t, _, _ in TARGETS:
                cs = [c for c in common[t]]
                out["common"][t] = _rho([v[c]["value"] for c in cs], [tg[c][t] for c in cs], it.sign) \
                    if it.data_status == "supported" else None
            vals_sorted = sorted(r["value"] for r in rows)
            out["value_stats"] = stats.describe(vals_sorted)
        if rows and p.methods.get("quintiles", True):
            out["quintiles"] = _quintiles(rows)
        if p.methods.get("portfolio", True):
            if not it.selects:
                out["portfolio"] = {"status": "no_selection_rule" if it.data_status == "supported" else "unsupported",
                                    "reason": ("資料尚未支援" if it.data_status != "supported" else
                                               it.override_note or "設定為不選股：只做全樣本統計與分組分析")}
            else:
                pf_set = set(pf_common)
                pool = [{"code": c, "value": v[c]["value"], "classification": v[c].get("classification")}
                        for c in codes if v[c]["eligible"] and (not p.common_sample or c in pf_set)]
                chosen, info = _select(it, pool, n_common_target)
                sim = _simulate([r["code"] for r in chosen], p, start, end)
                selections[k] = {r["code"] for r in chosen}
                out["portfolio"] = {"status": "ok" if chosen else "empty", "pool": len(pool), "selected": len(chosen),
                                    "selected_share": round(len(chosen) / len(pool), 4) if pool else None,
                                    "codes": [r["code"] for r in chosen], **info,
                                    "override_note": it.override_note,
                                    "insufficient": len(chosen) < p.min_selected,
                                    **{f: sim.get(f) for f in ("total_return_pct", "annualized_pct", "volatility_pct",
                                                               "sharpe", "max_drawdown_pct", "invested_count",
                                                               "excluded_count", "short_period")},
                                    "excluded": sim["excluded"], "flags": sim["flags"], "nav": sim["nav"]}
        items_out[k] = out
    bench = _simulate(codes, p, start, end) if p.methods.get("portfolio", True) else None
    if bench is not None:
        for k, o in items_out.items():
            pf = o.get("portfolio") or {}
            if pf.get("total_return_pct") is not None:
                pf["excess_vs_industry_pct"] = (round(pf["total_return_pct"] - bench["total_return_pct"], 4)
                                                if bench.get("total_return_pct") is not None else None)
                pf["excess_vs_market_pct"] = (round(pf["total_return_pct"] - mkt["total_return_pct"], 4)
                                              if mkt.get("available") and mkt.get("total_return_pct") is not None else None)
    sel_keys = list(selections)
    overlap = {"keys": sel_keys, "matrix": [[stats.jaccard(selections[a], selections[b]) for b in sel_keys] for a in sel_keys]}
    cond = None
    if p.conditions_item and p.conditions_item in keys and p.items[p.conditions_item].kind == "rules":
        cond = _conditions(p.items[p.conditions_item], values[p.conditions_item], tg, codes)
    return {"key": ind, "name": industry_info(ind)["name"], "n": n_ind, "items": items_out,
            "common_sample": {"items": analysable, "base": len(common_base),
                              **{t: len(common[t]) for t, _, _ in TARGETS},
                              "coverage": round(len(common_base) / n_ind, 4) if n_ind else None},
            "portfolio_common": {"enabled": p.common_sample, "items": selecting, "pool": len(pf_common),
                                 "target": n_common_target},
            "targets_available": {t: sum(tg[c][t] is not None for c in codes) for t, _, _ in TARGETS},
            "benchmark": None if bench is None else {
                "label": "自建研究基準：同產業研究母體等權重買入持有（非官方產業指數）",
                **{f: bench.get(f) for f in ("total_return_pct", "annualized_pct", "volatility_pct", "sharpe",
                                             "max_drawdown_pct", "invested_count", "excluded_count")},
                "nav": bench["nav"]},
            "overlap": overlap, "conditions": cond}


# ------------------------------------------------------------------ whole study
def _matrix(periods: list[dict], p: StudyParams) -> dict:
    """industry × item, averaged over periods (each period value is also kept)."""
    measures = {"rho_roe_next": ("own", "roe_next"), "rho_roa_next": ("own", "roa_next"),
                "rho_return": ("own", "return_pct")}
    cells = {}
    for ind in p.industries:
        for k in p.per_industry.get(ind, []):
            it = p.items[k]
            c = {"item": k, "industry": ind, "periods": []}
            for per in periods:
                o = per["industries"][ind]["items"].get(k, {})
                pf = o.get("portfolio") or {}
                row = {"start": per["start"], "coverage": o.get("coverage"),
                       "excess_vs_industry_pct": pf.get("excess_vs_industry_pct")}
                for m, (scope, t) in measures.items():
                    r = (o.get(scope) or {}).get(t) or {}
                    row[m] = r.get("rho_directed") if it.sign is not None else r.get("rho")
                    row[m + "_status"] = r.get("status") or ("unsupported" if it.data_status != "supported" else "no_data")
                c["periods"].append(row)
            for m in list(measures) + ["coverage", "excess_vs_industry_pct"]:
                xs = [r[m] for r in c["periods"] if r.get(m) is not None]
                c[m] = round(sum(xs) / len(xs), 4) if xs else None
                c[m + "_n_periods"] = len(xs)
            c["status"] = ("unsupported" if it.data_status != "supported" else
                           "ok" if c["coverage"] else "no_data")
            c["directed"] = it.sign is not None
            c["portfolio"] = "ok" if it.selects else ("no_selection" if it.data_status == "supported" else "unsupported")
            cells[f"{ind}|{k}"] = c
    return {"cells": cells,
            "note": "相關係數為各期間 Spearman ρ 的簡單平均（括號內為有值期數）；有方向的指標顯示方向調整後 ρ"
                    "（asc 指標乘以 −1，ρ > 0 代表排序越前、後續值越高），none／range 指標顯示原始 ρ。"}


def _bh(periods: list[dict]) -> int:
    refs = []
    for per in periods:
        for ind in per["industries"].values():
            for o in ind["items"].values():
                for scope in ("own", "common"):
                    for r in (o.get(scope) or {}).values():
                        if r and r.get("p_value") is not None:
                            refs.append(r)
    qs = stats.bh_adjust([r["p_value"] for r in refs])
    for r, q in zip(refs, qs):
        r["q_value"] = q
    return len(refs)


def panel_rows(per: dict, p: StudyParams) -> list[list]:
    """Long-format panel: one row per period × industry × company × item."""
    vals, tg = per["_values"], per["_targets"]
    out = []
    for ind in p.industries:
        res = per["industries"][ind]
        codes = sorted({c for k in p.per_industry.get(ind, []) for c in vals[k] if c in set(p.codes.get(ind, []))})
        common_sets = {t: None for t, _, _ in TARGETS}
        analysable = res["common_sample"]["items"]
        base = {c for c in codes if all(vals[k][c]["evaluable"] for k in analysable)}
        for t, _, _ in TARGETS:
            common_sets[t] = {c for c in base if tg[c][t] is not None}
        for k in p.per_industry.get(ind, []):
            it = p.items[k]
            o = res["items"][k]
            valid = sorted([(vals[k][c]["value"], c) for c in codes if vals[k][c]["evaluable"]])
            n = len(valid)
            pct, q = {}, {}
            i = 0
            while i < n:
                j = i
                while j + 1 < n and valid[j + 1][0] == valid[i][0]:
                    j += 1
                for t in range(i, j + 1):
                    pct[valid[t][1]] = round(100 * ((i + j) / 2) / (n - 1), 2) if n > 1 else 50.0
                    if n >= 2 * QUINTILES:
                        q[valid[t][1]] = f"Q{(QUINTILES * i) // n + 1}"
                i = j + 1
            sel = set((o.get("portfolio") or {}).get("codes") or [])
            for c in codes:
                v = vals[k][c]
                t = tg[c]
                out.append([per["start"], per["end"], per["base_fy"], per["next_fy"], c, ind, industry_info(ind)["name"],
                            k, it.name, it.kind, it.strategy_id, it.version, it.metric, it.direction,
                            it.label(it.selection) if it.selects else None,
                            v["value"], v["evaluable"], v.get("eligible"), v["reason"], v.get("classification"),
                            pct.get(c), q.get(c), c in sel if it.selects else None,
                            c in common_sets["roe_next"], c in common_sets["roa_next"], c in common_sets["return_pct"],
                            t["roe_next"], t["roa_next"], t["return_pct"], t["return_reason"], "；".join(t["flags"])])
    return out


PANEL_COLUMNS = [
    ("period_start", "選股日", "研究設定"), ("period_end", "觀察期間結束日", "研究設定"),
    ("base_fiscal_year", "選股使用的年報年度（選股日已可取得的最新年度）", "選股日可得"),
    ("next_fiscal_year", "次年 ROE／ROA 的年度", "後續觀察"),
    ("code", "股票代號", "識別"), ("research_industry", "研究產業代碼（分類版本中的代碼；官方產業別為 tw:<產業別>）", "識別"),
    ("research_industry_name", "研究產業名稱", "識別"),
    ("item_key", "策略或指標代碼（sN＝策略 N；piotroski；metric:指標）", "識別"), ("item_name", "策略或指標名稱", "識別"),
    ("item_kind", "rules（規則策略，值＝評分 0–100）／piotroski（值＝F-Score 0–9）／metric（值＝指標原始值）", "識別"),
    ("strategy_id", "策略 ID（規則策略）", "識別"), ("strategy_version", "策略版本（實驗時）", "識別"),
    ("metric", "指標代碼（metric 類）", "識別"),
    ("direction", "評估方向：desc 高值優先／asc 低值優先／none 不設定好壞方向（舊實驗可能有 range）", "研究設定"),
    ("selection_rule", "本次實驗實際使用的選股規則（空白＝不參與投資組合）", "研究設定"),
    ("value", "原始分數或指標值（空白＝無法計算，見 exclusion_reason）", "選股日可得"),
    ("evaluable", "是否可評估（有值；規則策略需非「資料不足」）", "選股日可得"),
    ("eligible", "是否進入選股母體（規則策略需通過硬性條件；門檻與區間在選股時套用，見 selection_rule）", "選股日可得"),
    ("exclusion_reason", "無法評估的原因", "選股日可得"),
    ("classification", "規則策略分類：full／partial／insufficient／fail", "選股日可得"),
    ("industry_pct_rank", "同產業同期間原始值百分位（0＝最低、100＝最高，同值取平均名次；與方向無關）", "選股日可得"),
    ("quintile", "五分位組別（Q1＝原始值最低；同值同組；有效樣本 < 10 家時空白）", "選股日可得"),
    ("selected", "是否入選投資組合（空白＝此項目不參與選股）", "研究設定"),
    ("in_common_roe_next", "是否在「次年 ROE」共同有效樣本", "研究設定"),
    ("in_common_roa_next", "是否在「次年 ROA」共同有效樣本", "研究設定"),
    ("in_common_return", "是否在「後續報酬」共同有效樣本", "研究設定"),
    ("roe_next", "次年 ROE（%）", "後續觀察"), ("roa_next", "次年 ROA（%）", "後續觀察"),
    ("return_pct", "觀察期間股票總報酬（%，含現金股利，未扣交易成本）", "後續觀察"),
    ("return_missing_reason", "沒有報酬的原因", "後續觀察"),
    ("return_flags", "企業行動與報酬品質警示（疑似分割減資、現金增資、股價中斷等）", "後續觀察"),
]


def run(full: Dataset, p: StudyParams, progress=None, check=None) -> dict:
    cache: dict = {}
    periods = []
    for k, (s, e) in enumerate(p.periods):
        if check:
            check()
        if progress:
            progress(f"期間 {k + 1}/{len(p.periods)}：{s.isoformat()} → {e.isoformat()}", k, len(p.periods))
        if e <= s:
            raise ValueError(f"觀察期間 {s} → {e}：結束日必須晚於選股日")
        periods.append(run_period(full, p, s, e, cache, check))
    n_tests = _bh(periods)
    panel = [r for per in periods for r in panel_rows(per, p)]
    for per in periods:
        per.pop("_values", None)
        per.pop("_targets", None)
    return {"industries": [{"key": k, "name": industry_info(k)["name"], "definition": industry_info(k)["definition"],
                            "n": len(p.codes.get(k, []))} for k in p.industries],
            "items": {k: it.public() for k, it in p.items.items()},
            "per_industry": p.per_industry, "periods": periods, "matrix": _matrix(periods, p),
            "tests": n_tests, "limitations": LIMITATIONS,
            "rules": {"quintile": stats.QUANTILE_TIE_RULE, "ties": TIE_RULE, "top_pct": PCT_RULE,
                      "min_spearman_n": MIN_SPEARMAN_N,
                      "common_sample": "共同有效樣本＝同一產業、同一期間內，所有可分析項目（策略與指標，不含資料尚未支援者）"
                                       "都有值，且該評估目標也有值的企業；三個評估目標分別計算。",
                      "portfolio_common": "勾選共同有效樣本時，所有參與選股的項目都從「每個選股項目都可評估」的同一母體選股，"
                                          "且選股家數相同（依該母體計算）；規則策略仍須通過自己的硬性條件，不足時不補入。",
                      "population": "全樣本分析的母體＝可評估的企業（規則策略：有分數且非「資料不足」，不論是否通過硬性條件；"
                                    "Piotroski：九項訊號齊全；指標：有值）；所有項目使用同一定義。",
                      "missing": "缺失與不適用值不計為 0，也不刪除有效負值；原因逐家記錄。"},
            "panel": {"columns": [c for c, _, _ in PANEL_COLUMNS], "rows": panel}}
