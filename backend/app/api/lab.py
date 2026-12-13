"""Research Lab API (策略研究): experiments run in background jobs and are stored with full settings."""

from __future__ import annotations

import math
import time
from typing import Literal
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db
from app.api.deps import dataset_dep, parse_definition, session_dep
from app.data import finmind
from app.indicators.dataset import Dataset
from app.lab import (backtest, compare, conditions, export, industry, jobs, market, metric_config, metric_rank, panel, pit,
                     piotroski, quality, research_industry, weights)
from app.lab.selection import PIOTROSKI_ID, SelectionRule
from app.models import Experiment, ResearchTemplate, Strategy

router = APIRouter(prefix="/api/lab", tags=["lab"])

KINDS = ("backtest", "compare", "conditions", "weights", "missing", "industry")
PIOTROSKI_NAME = "Piotroski F-Score（學術基準）"


def _clean(o):
    """JSON-safe copy: NaN / ±inf become null (browsers cannot parse NaN), numpy scalars become Python numbers."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        o = o.item()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return o


def _require_real(ds: Dataset) -> None:
    if ds.source != finmind.SOURCE:
        raise HTTPException(409, "策略研究只使用真實財報與股價。目前使用模擬資料，請到「設定 → 資料來源」切換為 FinMind 真實資料。")


# ------------------------------------------------------------------ request models
class StrategyRef(BaseModel):
    strategy_id: int | None = None
    baseline: str | None = None            # "piotroski" | "metric:<metric>:<desc|asc>"
    definition: dict | None = None         # an unsaved, edited definition
    name: str | None = None

    @model_validator(mode="after")
    def one(self):
        if sum(x is not None for x in (self.strategy_id, self.baseline, self.definition)) != 1:
            raise ValueError("策略需指定 strategy_id、baseline 或 definition 其中一項")
        return self


class Sel(BaseModel):
    mode: str = Field("full", pattern="^(full|pass|score|top_n|top_pct)$")
    threshold: float | None = Field(None, ge=0, le=100)
    top_n: int | None = Field(None, ge=1, le=500)
    piotroski_min: int = Field(8, ge=0, le=9)
    require_complete: bool = False
    top_pct: float | None = Field(None, gt=0, le=100)


class Period(BaseModel):
    start: date
    end: date


class Common(BaseModel):
    capital: float = Field(1_000_000, gt=0, le=1e11)
    allocation: str = Field("equal", pattern="^(equal|score)$")
    include_fees: bool = True
    include_dividends: bool = True
    rf_pct: float = Field(1.5, ge=-5, le=20)
    industries: list[str] = Field(default_factory=list)
    markets: list[str] = Field(default_factory=list)
    fy_start: int | None = None
    fy_end: int | None = None
    selection: Sel = Field(default_factory=Sel)


class BacktestReq(Common):
    strategy: StrategyRef
    periods: list[Period] = Field(min_length=1, max_length=24)
    population: str = Field("hard_pass", pattern="^(hard_pass|all_scored)$")


class CompareReq(Common):
    strategies: list[StrategyRef] = Field(min_length=2, max_length=8)
    period: Period
    min_selected: int = Field(5, ge=1, le=100)
    common_sample: bool = False


class ConditionsReq(Common):
    strategy: StrategyRef
    as_of: date | None = None
    end: date | None = None
    variants: dict = Field(default_factory=dict)


class WeightsReq(BaseModel):
    strategy: StrategyRef
    as_of: date | None = None
    industries: list[str] = Field(default_factory=list)
    markets: list[str] = Field(default_factory=list)
    config: dict = Field(default_factory=dict)


class MissingReq(BaseModel):
    strategy: StrategyRef
    as_of: date | None = None
    industries: list[str] = Field(default_factory=list)
    markets: list[str] = Field(default_factory=list)
    config: dict = Field(default_factory=dict)


class IndustryMethods(BaseModel):
    full_sample: bool = True
    quintiles: bool = True
    portfolio: bool = True


def _default_industry_selection() -> Sel:
    return Sel(mode="top_pct", top_pct=20)


class IndustryReq(BaseModel):
    industries: list[str] = Field(min_length=1, max_length=60)
    periods: list[Period] = Field(min_length=1, max_length=6)
    strategies: list[StrategyRef] = Field(default_factory=list, max_length=8)  # rule strategies and the Piotroski baseline
    common_metrics: list[str] = Field(default_factory=list, max_length=20)     # indicators studied in every industry
    industry_metrics: dict[str, list[str]] | None = None  # extra indicators of single industries (None = none)
    methods: IndustryMethods = Field(default_factory=IndustryMethods)
    # "default" (mode A): every item uses its own saved selection settings. "unified" (mode B): `selection`
    # (Top N / Top X %) replaces the cut-off of rankable items for this experiment only. Requests written before
    # per-item settings existed had one rule for every item, so a missing value means "unified".
    comparison_mode: Literal["default", "unified"] = "unified"
    selection: Sel = Field(default_factory=_default_industry_selection)
    common_sample: bool = True
    capital: float = Field(1_000_000, gt=0, le=1e11)
    include_fees: bool = True
    include_dividends: bool = True
    rf_pct: float = Field(1.5, ge=-5, le=20)
    conditions_strategy: int | None = None
    min_selected: int = Field(5, ge=1, le=100)

    @model_validator(mode="after")
    def check(self):
        bad = [i for i in self.industries if not research_industry.is_key(i)]
        if bad:
            raise ValueError(f"不支援的研究產業：{bad}")
        if self.comparison_mode == "unified" and self.selection.mode not in ("top_n", "top_pct"):
            raise ValueError("統一選股條件比較需為前 N 名（top_n）或前 X%（top_pct）")
        if self.selection.mode == "top_n" and not self.selection.top_n:
            raise ValueError("前 N 名需設定 N")
        if self.selection.mode == "top_pct" and not self.selection.top_pct:
            raise ValueError("前 X% 需設定 X")
        if self.industry_metrics is not None and any(not research_industry.is_key(k) for k in self.industry_metrics):
            raise ValueError("industry_metrics 只能包含研究產業")
        return self


class RunBody(BaseModel):
    kind: str
    name: str = Field("", max_length=120)
    params: dict


MODELS = {"backtest": BacktestReq, "compare": CompareReq, "conditions": ConditionsReq, "weights": WeightsReq,
          "missing": MissingReq, "industry": IndustryReq}


# ------------------------------------------------------------------ helpers
def _resolve(ref: StrategyRef, ds: Dataset, session: Session, allow_baseline: bool = True) -> dict:
    if ref.baseline is not None:
        if not allow_baseline:
            raise HTTPException(422, "此分析不支援這個基準策略")
        if metric_rank.is_key(ref.baseline):
            try:
                nm = metric_rank.name(ref.baseline)
            except ValueError as e:
                raise HTTPException(422, str(e))
            return {"key": ref.baseline, "name": nm, "version": None, "definition": ref.baseline, "raw": None}
        if ref.baseline != PIOTROSKI_ID:
            raise HTTPException(422, "此分析不支援這個基準策略")
        return {"key": PIOTROSKI_ID, "name": PIOTROSKI_NAME, "version": None, "definition": PIOTROSKI_ID, "raw": None}
    if ref.strategy_id is not None:
        s = session.get(Strategy, ref.strategy_id)
        if s is None:
            raise HTTPException(404, f"找不到策略 {ref.strategy_id}")
        d, _ = parse_definition(s.definition, ds)
        return {"key": f"s{s.id}", "id": s.id, "name": s.name, "version": s.version, "definition": d, "raw": s.definition}
    d, _ = parse_definition(ref.definition, ds)
    return {"key": "draft", "name": ref.name or "未儲存的策略設定", "version": None, "definition": d, "raw": ref.definition}


def _sel(c: Common) -> SelectionRule:
    return SelectionRule(c.selection.mode, c.selection.threshold, c.selection.top_n, c.selection.piotroski_min,
                         c.selection.require_complete, c.selection.top_pct)


def _bt_params(c: Common, start: date, end: date, population: str = "hard_pass") -> backtest.BacktestParams:
    return backtest.BacktestParams(as_of=start, end=end, capital=c.capital, allocation=c.allocation,
                                   include_fees=c.include_fees, include_dividends=c.include_dividends, rf_pct=c.rf_pct,
                                   industries=c.industries, markets=c.markets, fy_start=c.fy_start, fy_end=c.fy_end,
                                   selection=_sel(c), population=population)


def _meta(ds: Dataset, strategies: list[dict], methods: list[str], limitations: list[str], extra: dict | None = None) -> dict:
    s = ds.summary()
    ann = s["annual_periods"]
    return {"data_source": ds.source, "data_source_label": s["source_label"], "company_count": s["company_count"],
            "annual_range": f"{ann[0]}–{ann[-1]}" if ann else None, "latest_quarter": s["latest_quarter"],
            "strategies": [{"key": x["key"], "id": x.get("id"), "name": x["name"], "version": x.get("version"),
                            "definition": x["raw"]} for x in strategies],
            "methods": methods, "limitations": limitations, **(extra or {})}


BT_METHODS = [
    "以選股日當時可取得的財報（法定申報期限保守假設）重新計算所有指標與規則評分。",
    "依入選方式挑選企業，於選股日（或之後第一個交易日）以收盤價建立投資組合，持有至觀察期結束後賣出。",
    "投資組合價值 = 持股市值（未還原收盤價）＋ 現金（含已入帳現金股利）；最大回撤、波動率、Sharpe 以每日價值計算。",
    "年化報酬 = (1 + 總報酬)^(365.25 / 天數) − 1；波動率 = 日報酬標準差 × √252；Sharpe = (年化報酬 − 無風險利率) ÷ 波動率。",
    "分數與後續表現：Spearman 等級相關、分三組（依分數排名三等分）的 Kruskal–Wallis 檢定與高低分組 Mann–Whitney U 檢定。",
]


# ------------------------------------------------------------------ runners
def _execute(kind: str, name: str, req, ds: Dataset, session: Session):
    """Validate synchronously (errors -> 4xx), then return the background function."""
    if kind == "backtest":
        st = _resolve(req.strategy, ds, session)
        periods = [(p.start, p.end) for p in req.periods]
        for s, e in periods:
            if e <= s:
                raise HTTPException(422, f"觀察期間 {s} → {e}：結束日必須晚於選股日")
        base = _bt_params(req, periods[0][0], periods[0][1], req.population)
        methods = BT_METHODS + ([f"Piotroski F-Score 定義：{x}" for x in piotroski.LIMITATIONS] if st["key"] == PIOTROSKI_ID else [])
        methods += [f"單一指標排名：{x}" for x in metric_rank.LIMITATIONS] if metric_rank.is_key(st["key"]) else []

        def fn(progress, check):
            r = backtest.run_batch(ds, st["definition"], periods, base, progress, check)
            ok = [x for x in r["summary"] if "error" not in x]
            summary = {"periods": len(periods), "ok": len(ok), "strategy": st["name"],
                       "mean_total_return_pct": r["aggregate"]["total_return"]["mean"],
                       "mean_spearman": r["aggregate"]["spearman_return"]["mean"],
                       "selected": [x.get("selected") for x in ok]}
            return summary, r, _meta(ds, [st], methods, r["limitations"]), None
        return fn
    if kind == "compare":
        sts = [_resolve(r, ds, session) for r in req.strategies]
        if req.period.end <= req.period.start:
            raise HTTPException(422, "觀察期間結束日必須晚於選股日")
        p = _bt_params(req, req.period.start, req.period.end)

        def fn(progress, check):
            r = compare.run(ds, [{"key": s["key"], "name": s["name"], "version": s.get("version"),
                                  "definition": s["definition"]} for s in sts], p, req.min_selected, progress, check,
                            common_only=req.common_sample)
            summary = {"strategies": [{"name": s["name"], "selected": s.get("selected_count"),
                                       "total_return_pct": (s.get("portfolio") or {}).get("total_return_pct")}
                                      for s in r["strategies"]]}
            lim = r["limitations"] + (piotroski.LIMITATIONS if any(s["key"] == PIOTROSKI_ID for s in sts) else []) \
                + (metric_rank.LIMITATIONS if any(metric_rank.is_key(s["key"]) for s in sts) else [])
            return summary, r, _meta(ds, sts, BT_METHODS + [r["settings_note"], "重疊程度以 Jaccard 相似度 |A∩B| ÷ |A∪B| 計算。"]
                         + ([r["common_sample"]["note"]] if r["common_sample"].get("enabled") else []), lim), None
        return fn
    if kind == "conditions":
        st = _resolve(req.strategy, ds, session, allow_baseline=False)
        if req.as_of and req.end and req.end <= req.as_of:
            raise HTTPException(422, "觀察期間結束日必須晚於選股日")

        def fn(progress, check):
            r = conditions.run(ds, st["raw"], req.variants, _sel(req), req.as_of, req.end, req.capital, req.include_fees,
                               req.include_dividends, req.industries, req.markets, progress, check)
            ok = [v for v in r["variants"] if not v.get("error")]
            summary = {"variants": len(r["variants"]), "base_selected": ok[0]["selected_count"] if ok else None}
            lim = backtest.LIMITATIONS if r["with_returns"] else ["未指定選股日：使用目前最新財報，不計算後續報酬。"]
            return summary, r, _meta(ds, [st], ["每個變體都是原策略的複本，重新驗證後執行；不會修改已儲存的策略。",
                                                "排名變化以入選企業依評分排序的名次比較。"], lim), None
        return fn
    if kind == "weights":
        st = _resolve(req.strategy, ds, session, allow_baseline=False)

        def fn(progress, check):
            dset = pit.pit_dataset(ds, req.as_of) if req.as_of else ds
            r = weights.run(dset, st["raw"], req.config, req.industries, req.markets, progress, check)
            mc = r.get("monte_carlo") or {}
            summary = {"population": r["population"], "method": r["method"], "mc_n": mc.get("n"),
                       "mc_top_overlap": (mc.get("top_overlap") or {}).get("mean")}
            seed = (req.config.get("monte_carlo") or {}).get("seed") if mc else None
            return summary, r, _meta(ds, [st], ["只重新計算評分，條件判定結果不變（只改權重與給分方式）。", r["disclaimer"]],
                                     [pit.DEADLINE_NOTE] if req.as_of else []), seed
        return fn
    if kind == "industry":
        return _industry_job(req, ds, session)
    if kind == "missing":
        st = _resolve(req.strategy, ds, session, allow_baseline=False)

        def fn(progress, check):
            dset = pit.pit_dataset(ds, req.as_of) if req.as_of else ds
            r = quality.missing_experiment(dset, st["raw"], req.config, req.industries, req.markets, progress, check)
            summary = {"population": r["population"], "with_missing": r["with_missing"], "complete": r["complete"]}
            return summary, r, _meta(ds, [st], list(quality.METHODS.values()) + [r["artificial"]["note"]], []), r["artificial"]["seed"]
        return fn
    raise HTTPException(422, "未知的實驗類型")


def _metric_ok(m: str) -> bool:
    return m in metric_config.defaults() or any(x["key"] == m for x in metric_rank.metric_choices())


def _unified(req: IndustryReq) -> dict | None:
    if req.comparison_mode != "unified":
        return None
    m = req.selection.mode
    return {"mode": m, m: (req.selection.top_n or 10) if m == "top_n" else (req.selection.top_pct or 20.0)}


def _with_selection(it: industry.Item, default: dict, unified: dict | None) -> industry.Item:
    """Record the item's saved default spec and the spec this experiment uses (mode B may change the cut-off)."""
    it.selection_default = default
    if it.data_status != "supported":
        it.selection, it.override_note = None, "資料尚未支援"
    elif unified is not None:
        it.selection, it.override_note = metric_config.unified_override(it.kind, it.direction, default, unified)
    else:
        it.selection = default if default.get("mode") != "none" else None
        it.override_note = None if it.selection else "設定為不選股：只做全樣本統計與分組分析"
    return it


def _industry_job(req: IndustryReq, ds: Dataset, session: Session):
    for p_ in req.periods:
        if p_.end <= p_.start:
            raise HTTPException(422, f"觀察期間 {p_.start} → {p_.end}：結束日必須晚於選股日")
    sts = []
    for ref in req.strategies:
        if ref.baseline is not None and metric_rank.is_key(ref.baseline):
            raise HTTPException(422, "產業研究的單一指標請放在 common_metrics／industry_metrics（方向與選股方式取自研究設定）")
        sts.append(_resolve(ref, ds, session))
    snap = metric_config.snapshot(session)
    ov = snap["overrides"]
    eff = metric_config.effective(overrides=ov)
    unified = _unified(req)
    items: dict[str, industry.Item] = {}
    for s_ in sts:
        if s_["key"] == PIOTROSKI_ID:
            st = metric_config.item_setting(ov, "piotroski", "piotroski")
            items[s_["key"]] = _with_selection(industry.Item(s_["key"], s_["name"], "piotroski"), st["selection"], unified)
        else:
            st = metric_config.item_setting(ov, f"strategy:{s_['id']}", "rules") if s_.get("id") else \
                {"selection": metric_config.default_selection("rules")}
            items[s_["key"]] = _with_selection(
                industry.Item(s_["key"], s_["name"], "rules", s_["definition"], strategy_id=s_.get("id"),
                              version=s_.get("version")), st["selection"], unified)
    ind_metrics = {i: list((req.industry_metrics or {}).get(i, [])) for i in req.industries}
    all_metrics = list(dict.fromkeys(req.common_metrics + [m for v in ind_metrics.values() for m in v]))
    for m in all_metrics:
        if not _metric_ok(m):
            raise HTTPException(422, f"不支援的指標：{m}")
        e_ = eff.get(m)
        if e_ is None:  # a registered indicator outside the research library: registry-based direction
            from app.indicators.registry import METRICS
            d = metric_rank.default_direction(m)
            it = industry.Item(f"metric:{m}", METRICS[m].name, "metric", metric=m, direction=d)
            items[it.key] = _with_selection(it, metric_config.default_selection("metric", d), unified)
        else:
            it = industry.Item(f"metric:{m}", e_["name"], "metric", metric=m, direction=e_["direction"],
                               data_status=e_["data_status"], unsupported_reason=e_.get("unsupported_reason"))
            items[it.key] = _with_selection(it, e_["selection"], unified)
    per = {i: list(dict.fromkeys([s_["key"] for s_ in sts] + [f"metric:{m}" for m in req.common_metrics + ind_metrics[i]]))
           for i in req.industries}
    cond_key = None
    if req.conditions_strategy is not None:
        cond_key = f"s{req.conditions_strategy}"
        if cond_key not in items:  # any rule strategy can be analysed, whether or not it is compared
            s_ = _resolve(StrategyRef(strategy_id=req.conditions_strategy), ds, session)
            items[cond_key] = industry.Item(cond_key, s_["name"], "rules", s_["definition"], strategy_id=s_["id"],
                                            version=s_["version"], condition_only=True,
                                            override_note="只用於策略條件分析，不參與比較的投資組合")
            sts.append(s_)
            for i in per:
                per[i].append(cond_key)
        elif items[cond_key].kind != "rules":
            raise HTTPException(422, "條件分析需為規則策略")
    if not any(per.values()):
        raise HTTPException(422, "請至少選擇一個策略或指標")
    codes = research_industry.mapping(session)
    if not any(codes.get(i) for i in req.industries):
        raise HTTPException(422, "所選研究產業都沒有已分類的企業")
    params = industry.StudyParams(industries=list(req.industries), codes=codes,
                                  periods=[(p_.start, p_.end) for p_ in req.periods], items=items, per_industry=per,
                                  unified=unified, common_sample=req.common_sample, capital=req.capital,
                                  include_fees=req.include_fees, include_dividends=req.include_dividends, rf_pct=req.rf_pct,
                                  methods=req.methods.model_dump(), conditions_item=cond_key, min_selected=req.min_selected)
    cls = research_industry.report(session)
    cls_meta = {k: v for k, v in cls.items() if k != "companies"}
    cls_meta["codes"] = {i: codes.get(i, []) for i in req.industries}
    mode_text = ("比較模式 A：各策略與指標依自己的預設研究設定選股，入選家數可能不同。" if unified is None else
                 f"比較模式 B：可排名的項目暫時改用統一的{'前 ' + str(unified['top_n']) + ' 名' if unified['mode'] == 'top_n' else '前 ' + format(unified['top_pct'], 'g') + '%'}"
                 "（不修改項目的預設設定；必要條件、有效值限制與區間照舊；不能排名的項目不參與投資組合）。")
    methods = BT_METHODS + [
        "產業研究：每個研究產業分別計算樣本、排名、百分位、五分位與覆蓋率；不同產業不混合排名。",
        "全樣本有效性：各策略／指標原始值與次年 ROE、次年 ROA、後續報酬的 Spearman ρ；分別以各自有效樣本與共同有效樣本（每個評估目標分開）計算。",
        "五分位：依原始值由低至高分組（Q1 最低），同值不拆開。", mode_text,
        "共同有效樣本（投資組合）：只限定「每個選股項目都能評估」的企業，各項目再套用自己的選股條件；不要求企業符合其他項目的條件。",
        "產業基準：同產業研究母體等權重買入持有（自建研究基準，非官方產業指數）；大盤為補充比較。"]
    lim = industry.LIMITATIONS + (piotroski.LIMITATIONS if any(s_["key"] == PIOTROSKI_ID for s_ in sts) else [])

    def fn(progress, check):
        r = industry.run(ds, params, progress, check)
        summary = {"industries": [i["name"] for i in r["industries"]], "periods": len(r["periods"]),
                   "items": len(r["items"]), "tests": r["tests"], "comparison_mode": req.comparison_mode}
        meta = _meta(ds, sts, methods, lim, {
            "metric_settings": snap, "classification": cls_meta, "candidates": per,
            "comparison_mode": req.comparison_mode, "unified": unified, "selection_rule": mode_text,
            "periods": [{"start": a.isoformat(), "end": b.isoformat()} for a, b in params.periods],
            "rules": r["rules"], "items": r["items"]})
        return summary, r, meta, None
    return fn


@router.post("/experiments", status_code=202)
def run_experiment(body: RunBody, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    _require_real(ds)
    if body.kind not in MODELS:
        raise HTTPException(422, "未知的實驗類型")
    try:
        req = MODELS[body.kind].model_validate(body.params)
    except Exception as e:
        raise HTTPException(422, f"參數錯誤：{e}")
    fn = _execute(body.kind, body.name, req, ds, session)
    name = body.name.strip() or f"{export.KIND_LABEL[body.kind]} {time.strftime('%Y-%m-%d %H:%M')}"
    params = req.model_dump(mode="json")

    def job(progress, check):
        t = time.time()
        summary, result, meta, seed = fn(progress, check)
        with db.SessionLocal() as s:
            e = Experiment(kind=body.kind, name=name, params=params, meta=_clean(meta), summary=_clean(summary), result=_clean(result),
                           seed=seed, duration_s=round(time.time() - t, 2))
            s.add(e)
            s.commit()
            return e.id

    return {"job_id": jobs.start(body.kind, name, job)}


@router.get("/jobs/{job_id}")
def job_status(job_id: str):
    j = jobs.get(job_id)
    if j is None:
        raise HTTPException(404, "找不到這個工作（伺服器重啟後進行中的工作會消失）")
    return j


@router.delete("/jobs/{job_id}")
def cancel_job(job_id: str):
    return {"cancelled": jobs.cancel(job_id)}


@router.get("/experiments")
def list_experiments(kind: str | None = None, session: Session = Depends(session_dep)):
    q = select(Experiment).order_by(Experiment.id.desc())
    if kind:
        q = q.where(Experiment.kind == kind)
    return {"experiments": [{"id": e.id, "kind": e.kind, "kind_label": export.KIND_LABEL.get(e.kind, e.kind), "name": e.name,
                             "created_at": e.created_at.isoformat(), "duration_s": e.duration_s, "seed": e.seed,
                             "summary": e.summary, "strategies": [s["name"] for s in e.meta.get("strategies", [])]}
                            for e in session.scalars(q.limit(300)).all()]}


@router.get("/experiments/{eid}")
def get_experiment(eid: int, session: Session = Depends(session_dep)):
    e = session.get(Experiment, eid)
    if e is None:
        raise HTTPException(404, "找不到實驗")
    result = e.result
    if e.kind == "industry":  # the long company panel is only served through the CSV export
        result = {k: v for k, v in e.result.items() if k != "panel"}
    return {"id": e.id, "kind": e.kind, "name": e.name, "created_at": e.created_at.isoformat(), "duration_s": e.duration_s,
            "seed": e.seed, "params": e.params, "meta": e.meta, "summary": e.summary, "result": result,
            "tables": list(export.tables(e).keys())}


@router.delete("/experiments/{eid}", status_code=204)
def delete_experiment(eid: int, session: Session = Depends(session_dep)):
    e = session.get(Experiment, eid)
    if e is not None:
        session.delete(e)
        session.commit()


@router.get("/experiments/{eid}/export")
def export_experiment(eid: int, format: str = "json", table: str | None = None, session: Session = Depends(session_dep),
                      ds: Dataset = Depends(dataset_dep)):
    e = session.get(Experiment, eid)
    if e is None:
        raise HTTPException(404, "找不到實驗")
    base = f"experiment-{e.id}-{e.kind}"
    if format == "json":
        return Response(export.to_json(e), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{base}.json"'})
    if format == "md":
        return Response(export.to_markdown(e), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{base}.md"'})
    if format == "csv":
        ts = export.tables(e)
        t = table or next(iter(ts), None)
        if t not in ts:
            raise HTTPException(404, f"沒有這個表格；可用：{', '.join(ts)}")
        return Response(export.to_csv(e, t), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{base}-{t}.csv"'})
    if format in ("panel", "panel_columns") and e.kind == "industry":
        return _industry_panel(e, format, base)
    if format in ("panel", "panel_columns"):
        if e.kind not in ("backtest", "compare"):
            raise HTTPException(422, "逐家企業資料只提供歷史策略驗證與多策略比較")
        cols, rows, doc, notes = _panel(e, ds)
        if format == "panel":
            return Response(panel.to_csv(cols, rows), media_type="text/csv; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{base}-companies.csv"'})
        return Response(panel.dictionary_csv(doc, notes), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{base}-companies-columns.csv"'})
    raise HTTPException(422, "format 需為 json、md、csv、panel 或 panel_columns")


def _industry_exp(session: Session, eid: int) -> Experiment:
    e = session.get(Experiment, eid)
    if e is None:
        raise HTTPException(404, "找不到實驗")
    if e.kind != "industry":
        raise HTTPException(422, "入選企業明細只提供產業研究實驗")
    return e


def _csv_response(cols: list[str], rows: list[dict], filename: str) -> Response:
    """Industry keys can be Chinese (tw:<產業別>): ASCII fallback name plus the RFC 5987 UTF-8 name."""
    from urllib.parse import quote
    ascii_name = filename.encode("ascii", "ignore").decode() or "selection.csv"
    return Response(panel.to_csv(cols, rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"})


@router.get("/experiments/{eid}/industry/selection")
def industry_selection(eid: int, period: str, industry: str, item: str,
                       scope: Literal["selected", "all"] = "selected", format: Literal["json", "csv"] = "json",
                       session: Session = Depends(session_dep)):
    """Company list of one item in one industry and period, read from the stored panel and portfolio results
    (point-in-time values and the actual selection of that run; nothing is re-selected)."""
    from app.lab import industry_detail
    e = _industry_exp(session, eid)
    try:
        d = industry_detail.selection_detail(e.result, period, industry, item, scope, session)
    except industry_detail.DetailError as ex:
        raise HTTPException(404, str(ex))
    if format == "csv":
        cols, rows = industry_detail.detail_csv(d)
        return _csv_response(cols, rows, f"experiment-{e.id}-selection-{period}-{industry}-{item}-{scope}.csv".replace(":", "_"))
    return d


@router.get("/experiments/{eid}/industry/selection-matrix")
def industry_selection_matrix(eid: int, period: str, industry: str, only_selected: bool = False,
                              format: Literal["json", "csv"] = "json", session: Session = Depends(session_dep)):
    """Company × item selection status for one industry and period, from the stored panel."""
    from app.lab import industry_detail
    e = _industry_exp(session, eid)
    try:
        d = industry_detail.selection_matrix(e.result, period, industry, only_selected, session)
    except industry_detail.DetailError as ex:
        raise HTTPException(404, str(ex))
    if format == "csv":
        cols, rows = industry_detail.matrix_csv(d)
        return _csv_response(cols, rows, f"experiment-{e.id}-selection-matrix-{period}-{industry}.csv".replace(":", "_"))
    return d


def _industry_panel(e: Experiment, format: str, base: str) -> Response:
    """Long-format panel stored with the experiment (computed when it ran, so it never changes afterwards)."""
    pnl = (e.result or {}).get("panel") or {"columns": [], "rows": []}
    if format == "panel":
        cols = ["experiment_id"] + pnl["columns"]
        rows = [dict(zip(cols, [e.id] + list(r))) for r in pnl["rows"]]
        return Response(panel.to_csv(cols, rows), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{base}-companies-long.csv"'})
    doc = [{"column": "experiment_id", "description": "實驗紀錄編號", "timing": "識別", "unit": ""}] + [
        {"column": c, "description": d, "timing": t, "unit": "%" if c in ("roe_next", "roa_next", "return_pct") else ""}
        for c, d, t in industry.PANEL_COLUMNS if c in pnl["columns"]]
    notes = ["長格式（long format）：每列＝一個選股期間 × 一個研究產業 × 一家企業 × 一個策略或指標；"
             "pandas 可用 pivot_table(index=[period_start, code], columns=item_key, values=value) 轉成寬格式。",
             "空白儲存格＝缺值或不適用（未填補、未補 0）；原因寫在 exclusion_reason／return_missing_reason。",
             "timing：選股日可得＝只用選股日已到法定公告期限的財報；後續觀察＝選股日之後才知道的結果；研究設定＝依實驗設定產生的標記。",
             "value 單位依指標而定：比率為百分比數值（15 = 15%）、倍數、天數；規則策略為評分 0–100；Piotroski 為 F-Score 0–9。",
             "本表於實驗執行時產生並與實驗一起保存；之後修改預設設定、策略或資料都不會改變它。",
             "UTF-8（無 BOM）、逗號分隔、布林值為 True／False；Google Colab：pd.read_csv(path)。"]
    return Response(panel.dictionary_csv(doc, notes), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base}-companies-long-columns.csv"'})


_PANEL_CACHE: dict[tuple, tuple] = {}


def _panel(e: Experiment, ds: Dataset):
    """Rebuild the company-level panel from the experiment's stored settings and stored strategy definitions."""
    _require_real(ds)
    ck = (e.id, id(ds))
    if ck in _PANEL_CACHE:
        return _PANEL_CACHE[ck]
    try:
        req = MODELS[e.kind].model_validate(e.params)
    except Exception as err:
        raise HTTPException(422, f"實驗參數無法重建：{err}")
    strategies = []
    for s in (e.meta or {}).get("strategies", []):
        k = s["key"]
        if k == PIOTROSKI_ID or metric_rank.is_key(k):
            d = k
        else:
            d, _ = parse_definition(s["definition"], ds)  # the definition stored with the experiment, not today's
        strategies.append({"key": k, "id": s.get("id"), "name": s["name"], "definition": d})
    if e.kind == "backtest":
        periods = [(p.start, p.end) for p in req.periods]
        base = _bt_params(req, periods[0][0], periods[0][1], req.population)
        common_only = False
    else:
        periods = [(req.period.start, req.period.end)]
        base = _bt_params(req, req.period.start, req.period.end)
        common_only = req.common_sample
    cols, rows, doc = panel.build(ds, strategies, periods, base, common_only, e.id)
    notes = ["每列＝一家企業 × 一個選股期間；匯出整個評估母體（含未通過篩選、資料缺失與未入選的企業）。",
             "空白儲存格＝缺值（無法取得或無法計算），未做任何填補；原因寫在同列的 *_reason(s) 欄位。",
             "timing：選股日可得＝只用選股日已到法定公告期限的財報；後續觀察＝選股日之後才知道的結果；研究設定＝依實驗設定產生的入選與母體標記。",
             "金額單位千元；比率為百分比數值（15 = 15%）；布林值為 True／False。",
             "依實驗紀錄中儲存的設定與策略定義重新計算，資料來源為 FinMind 資料庫目前的內容。"]
    stored = e.result or {}
    mism = []
    if e.kind == "backtest":
        for per in stored.get("periods", []):
            if not per.get("ok"):
                continue
            want = {x["code"] for x in per["selected"]}
            pf = panel.prefix(strategies[0])
            got = {r["code"] for r in rows if r["period_start"] == per["period"]["start"] and r.get(f"{pf}_selected")}
            if want != got:
                mism.append(per["period"]["start"])
    else:
        for st in stored.get("strategies", []):
            if st.get("error"):
                continue
            s = next((x for x in strategies if x["key"] == st["key"]), None)
            if s is None:
                continue
            got = {r["code"] for r in rows if r.get(f"{panel.prefix(s)}_selected")}
            if set(st.get("codes", [])) != got:
                mism.append(st["name"])
    notes.append("核對：重新計算的入選名單與實驗紀錄一致。" if not mism else
                 f"注意：以下的入選名單與實驗紀錄不同（資料庫或程式在實驗後已更新）：{'、'.join(mism)}。表中數字為目前重新計算的結果。")
    out = (cols, rows, doc, notes)
    _PANEL_CACHE.clear()
    _PANEL_CACHE[ck] = out
    return out


# ------------------------------------------------------------------ synchronous helpers
@router.get("/meta")
def lab_meta(ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    strategies = session.scalars(select(Strategy).order_by(Strategy.updated_at.desc())).all()
    ref = market.prices("2330") or next((market.prices(c) for c in ds.companies if market.prices(c)), ())
    bench_cached = (finmind.CACHE_DIR / f"{market.BENCHMARK[0]}_{market.BENCHMARK[1]}_{finmind.START_DATE}.json").exists()
    ann = ds.periods["annual"]
    return {"real_data": ds.source == finmind.SOURCE, "source": ds.source,
            "strategies": [{"id": s.id, "name": s.name, "version": s.version, "description": s.description} for s in strategies],
            "baselines": [{"key": PIOTROSKI_ID, "name": PIOTROSKI_NAME, "kind": "piotroski", "signals": piotroski.SIGNALS,
                           "limitations": piotroski.LIMITATIONS}] + metric_rank.baselines(),
            "rank_metrics": metric_rank.metric_choices(metric_config.effective(session)),
            "industries": ds.industries, "markets": ["上市", "上櫃"],
            "annual_periods": ann, "price_range": [ref[0][0], ref[-1][0]] if ref else None,
            "earliest_selection_date": pit.available_on(int(ann[0]), 0).isoformat() if ann else None,
            "announce_rule": pit.DEADLINE_NOTE, "benchmark": {"label": market.BENCHMARK_LABEL, "cached": bench_cached}}


@router.get("/industry/meta")
def industry_meta(ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    """Research industries, the indicator library with data availability, and the study defaults."""
    cls = research_industry.report(session)
    codes = research_industry.mapping(session)
    eff = metric_config.effective(session)
    i = ds.latest_index("annual")
    lib = []
    for k, v in eff.items():
        cov = {}
        for ind, cs in codes.items():
            cs = [c for c in cs if c in ds.companies]
            n = sum(ds.point(c, k, "annual", i).value is not None for c in cs) if v["data_status"] == "supported" else 0
            cov[ind] = {"n": len(cs), "valid": n, "coverage": round(n / len(cs), 4) if cs else None}
        lib.append({**v, "references": [{"id": r, **metric_config.SOURCES[r]} for r in v["references"]],
                    "availability": cov, "availability_period": ds.label_at("annual", i)})
    return {"classification": {k: v for k, v in cls.items() if k != "companies"},
            "metric_library": lib, "config_version": metric_config.CONFIG_VERSION,
            "preferences": metric_config.preference_state(session), "directions": metric_config.DIRECTIONS,
            "settings": _settings_state(session), "modes": metric_config.MODES, "origins": metric_config.ORIGINS,
            # generic defaults only: a research case (industries, strategies, candidate indicators) is a template
            "defaults": {"industries": [], "common_metrics": [], "industry_metrics": {}, "strategies": [],
                         "comparison_mode": "default",
                         "periods": [{"start": "2023-07-01", "end": "2024-06-30"}, {"start": "2024-07-01", "end": "2025-06-30"},
                                     {"start": "2025-07-01", "end": "2026-06-30"}],
                         "selection": {"mode": "top_pct", "top_pct": 20, "top_n": 10}, "conditions_strategy": None},
            "limitations": industry.LIMITATIONS}


@router.get("/industry/classification")
def industry_classification(summary: bool = False, session: Session = Depends(session_dep)):
    """summary=true leaves out the per-company rows (industry list, counts and sources only)."""
    r = research_industry.report(session)
    return {k: v for k, v in r.items() if k != "companies"} if summary else r


class PreferenceReq(BaseModel):
    metric: str
    direction: str | None = None  # None = restore the default
    range: list[float] | None = None
    note: str = Field("", max_length=300)


@router.get("/metric-preferences")
def metric_preferences(session: Session = Depends(session_dep)):
    return {**metric_config.preference_state(session), "history": metric_config.history(session)}


@router.post("/metric-preferences")
def save_metric_preference(body: PreferenceReq, session: Session = Depends(session_dep)):
    """Every change is saved as a new preference version; finished experiments keep their own snapshot."""
    try:
        return metric_config.save_preference(session, body.metric, body.direction, body.range, body.note)
    except ValueError as e:
        raise HTTPException(422, str(e))


class SettingReq(BaseModel):
    key: str = Field(min_length=1, max_length=80)  # indicator key, strategy:<id> or piotroski
    direction: Literal["desc", "asc", "none"] | None = None
    selection: dict | None = None
    note: str = Field("", max_length=300)
    reset: bool = False


def _settings_state(session: Session) -> dict:
    ov = metric_config.overrides_of(session)
    sts = session.scalars(select(Strategy).order_by(Strategy.id)).all()
    return {**metric_config.preference_state(session),
            "strategies": [{**metric_config.item_setting(ov, f"strategy:{s_.id}", "rules"), "id": s_.id, "name": s_.name,
                            "version": s_.version} for s_ in sts],
            "piotroski": {**metric_config.item_setting(ov, "piotroski", "piotroski"), "name": PIOTROSKI_NAME},
            "metrics": list(metric_config.effective(overrides=ov).values())}


@router.get("/research-settings")
def research_settings(session: Session = Depends(session_dep)):
    """Default research settings of every strategy, the Piotroski baseline and every indicator (with versions)."""
    return {**_settings_state(session), "modes": metric_config.MODES, "origins": metric_config.ORIGINS,
            "directions": metric_config.DIRECTIONS, "history": metric_config.history(session)}


@router.post("/research-settings")
def save_research_setting(body: SettingReq, session: Session = Depends(session_dep)):
    """Saved as a new settings version; experiments already run keep the settings they recorded."""
    if body.key.startswith("strategy:"):
        sid = body.key.split(":", 1)[1]
        if not sid.isdigit() or session.get(Strategy, int(sid)) is None:
            raise HTTPException(404, "找不到策略")
    try:
        metric_config.save_setting(session, body.key, body.direction, body.selection, body.note, body.reset)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return _settings_state(session)


class TemplateBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=2000)
    params: dict


def _template_out(t) -> dict:
    return {"id": t.id, "name": t.name, "description": t.description, "kind": t.kind, "params": t.params,
            "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat() if t.updated_at else None}


def _check_template(params: dict) -> dict:
    try:
        return IndustryReq.model_validate(params).model_dump(mode="json")
    except Exception as e:
        raise HTTPException(422, f"範本設定不完整或格式錯誤：{e}")


@router.get("/templates")
def list_templates(session: Session = Depends(session_dep)):
    return [_template_out(t) for t in session.scalars(select(ResearchTemplate).order_by(ResearchTemplate.id)).all()]


@router.post("/templates", status_code=201)
def create_template(body: TemplateBody, session: Session = Depends(session_dep)):
    t = ResearchTemplate(name=body.name.strip(), description=body.description, kind="industry",
                         params=_check_template(body.params))
    session.add(t)
    session.commit()
    return _template_out(t)


@router.put("/templates/{tid}")
def update_template(tid: int, body: TemplateBody, session: Session = Depends(session_dep)):
    t = session.get(ResearchTemplate, tid)
    if t is None:
        raise HTTPException(404, "找不到範本")
    t.name, t.description, t.params = body.name.strip(), body.description, _check_template(body.params)
    session.commit()
    return _template_out(t)


@router.delete("/templates/{tid}", status_code=204)
def delete_template(tid: int, session: Session = Depends(session_dep)):
    t = session.get(ResearchTemplate, tid)
    if t is not None:
        session.delete(t)
        session.commit()


@router.get("/quality")
def data_quality(ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    return quality.report(ds, session)


@router.get("/pit")
def pit_preview(as_of: date, ds: Dataset = Depends(dataset_dep)):
    """Which statements a selection on `as_of` may use (P0 transparency)."""
    _require_real(ds)
    try:
        pds = pit.pit_dataset(ds, as_of)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return pit.pit_summary(pds, as_of)


@router.get("/companies/{code}/raw")
def company_raw(code: str, as_of: date | None = None, ds: Dataset = Depends(dataset_dep)):
    """Raw annual statements of one company (optionally as known on `as_of`) for drill-down from charts."""
    if code not in ds.companies:
        raise HTTPException(404, "找不到公司")
    dset = pit.pit_dataset(ds, as_of) if as_of else ds
    c = dset.companies[code]
    from app.models import RAW_FIELDS
    rows = [{"label": r["label"], **({k: r.get(k) for k in RAW_FIELDS} if not r.get("_absent") else {"absent": True})}
            for r in c.rows["annual"]]
    return {"code": code, "name": c.name, "industry": c.industry, "as_of": as_of.isoformat() if as_of else None,
            "fields": {k: {"name": v[0], "unit": v[2]} for k, v in RAW_FIELDS.items()}, "annual": rows,
            "available_on": {lbl: pit.available_on(int(lbl), 0).isoformat() for lbl in dset.periods["annual"]}}
