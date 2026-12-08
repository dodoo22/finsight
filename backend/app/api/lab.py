"""Research Lab API (策略研究): experiments run in background jobs and are stored with full settings."""

from __future__ import annotations

import math
import time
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
from app.lab import backtest, compare, conditions, export, jobs, market, metric_rank, pit, piotroski, quality, weights
from app.lab.selection import PIOTROSKI_ID, SelectionRule
from app.models import Experiment, Strategy

router = APIRouter(prefix="/api/lab", tags=["lab"])

KINDS = ("backtest", "compare", "conditions", "weights", "missing")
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
    mode: str = Field("full", pattern="^(full|pass|score|top_n)$")
    threshold: float | None = Field(None, ge=0, le=100)
    top_n: int | None = Field(None, ge=1, le=500)
    piotroski_min: int = Field(8, ge=0, le=9)
    require_complete: bool = False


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


class RunBody(BaseModel):
    kind: str
    name: str = Field("", max_length=120)
    params: dict


MODELS = {"backtest": BacktestReq, "compare": CompareReq, "conditions": ConditionsReq, "weights": WeightsReq,
          "missing": MissingReq}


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
                         c.selection.require_complete)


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
    if kind == "missing":
        st = _resolve(req.strategy, ds, session, allow_baseline=False)

        def fn(progress, check):
            dset = pit.pit_dataset(ds, req.as_of) if req.as_of else ds
            r = quality.missing_experiment(dset, st["raw"], req.config, req.industries, req.markets, progress, check)
            summary = {"population": r["population"], "with_missing": r["with_missing"], "complete": r["complete"]}
            return summary, r, _meta(ds, [st], list(quality.METHODS.values()) + [r["artificial"]["note"]], []), r["artificial"]["seed"]
        return fn
    raise HTTPException(422, "未知的實驗類型")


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
    return {"id": e.id, "kind": e.kind, "name": e.name, "created_at": e.created_at.isoformat(), "duration_s": e.duration_s,
            "seed": e.seed, "params": e.params, "meta": e.meta, "summary": e.summary, "result": e.result,
            "tables": list(export.tables(e).keys())}


@router.delete("/experiments/{eid}", status_code=204)
def delete_experiment(eid: int, session: Session = Depends(session_dep)):
    e = session.get(Experiment, eid)
    if e is not None:
        session.delete(e)
        session.commit()


@router.get("/experiments/{eid}/export")
def export_experiment(eid: int, format: str = "json", table: str | None = None, session: Session = Depends(session_dep)):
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
    raise HTTPException(422, "format 需為 json、md 或 csv")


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
            "rank_metrics": metric_rank.metric_choices(),
            "industries": ds.industries, "markets": ["上市", "上櫃"],
            "annual_periods": ann, "price_range": [ref[0][0], ref[-1][0]] if ref else None,
            "earliest_selection_date": pit.available_on(int(ann[0]), 0).isoformat() if ann else None,
            "announce_rule": pit.DEADLINE_NOTE, "benchmark": {"label": market.BENCHMARK_LABEL, "cached": bench_cached}}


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
