from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import dataset_dep, parse_definition, session_dep
from app.data.sources import source_label
from app.indicators.dataset import Dataset
from app.models import AnalysisRun, Strategy
from app.screening.ranking import screen
from app.strategies import service

router = APIRouter(prefix="/api", tags=["strategies"])


class StrategyBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=2000)
    category: str = "custom"
    definition: dict
    change_note: str = ""


def _get(session: Session, sid: int) -> Strategy:
    s = session.get(Strategy, sid)
    if s is None:
        raise HTTPException(404, "找不到策略")
    return s


@router.get("/strategies")
def list_strategies(session: Session = Depends(session_dep)):
    rows = session.scalars(select(Strategy).order_by(Strategy.updated_at.desc())).all()
    out = []
    for s in rows:
        last = session.scalars(select(AnalysisRun).where(AnalysisRun.strategy_id == s.id)
                               .order_by(AnalysisRun.id.desc()).limit(1)).first()
        item = service.strategy_public(s, with_definition=False)
        item["last_run"] = None if last is None else {"id": last.id, "run_at": last.run_at.isoformat(),
                                                      "counts": last.summary.get("counts")}
        out.append(item)
    return {"strategies": out}


@router.post("/strategies", status_code=201)
def create_strategy(body: StrategyBody, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    parse_definition(body.definition, ds)
    s = service.create(session, body.name, body.description, body.definition, body.category,
                       body.change_note or "建立策略")
    return service.strategy_public(s)


@router.get("/strategies/{sid}")
def get_strategy(sid: int, session: Session = Depends(session_dep)):
    return service.strategy_public(_get(session, sid))


@router.put("/strategies/{sid}")
def update_strategy(sid: int, body: StrategyBody, ds: Dataset = Depends(dataset_dep),
                    session: Session = Depends(session_dep)):
    s = _get(session, sid)
    parse_definition(body.definition, ds)
    s.category = body.category
    service.update(session, s, body.name, body.description, body.definition, body.change_note)
    return service.strategy_public(s)


@router.delete("/strategies/{sid}", status_code=204)
def delete_strategy(sid: int, session: Session = Depends(session_dep)):
    session.delete(_get(session, sid))
    session.commit()


@router.post("/strategies/{sid}/duplicate", status_code=201)
def duplicate_strategy(sid: int, session: Session = Depends(session_dep)):
    return service.strategy_public(service.duplicate(session, _get(session, sid)))


class DeriveBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    research_industries: list[str] = Field(default_factory=list, max_length=60)
    hypothesis: str = Field("", max_length=2000)
    reason: str = Field("", max_length=2000)
    exploratory: bool = True


class ResearchNoteBody(BaseModel):
    source: str | None = Field(None, max_length=500)
    hypothesis: str | None = Field(None, max_length=2000)
    reason: str | None = Field(None, max_length=2000)
    research_industries: list[str] | None = Field(None, max_length=60)


def _check_industries(keys: list[str] | None) -> None:
    from app.lab.research_industry import is_key
    bad = [k for k in keys or [] if not is_key(k)]
    if bad:
        raise HTTPException(422, f"不支援的研究產業：{bad}")


@router.post("/strategies/{sid}/derive", status_code=201)
def derive_strategy(sid: int, body: DeriveBody, session: Session = Depends(session_dep)):
    """Create a derived strategy (a copy of the current version) that keeps a reference to the original."""
    _check_industries(body.research_industries)
    s = service.derive(session, _get(session, sid), body.name, body.research_industries, body.hypothesis, body.reason,
                       body.exploratory)
    return service.strategy_public(s)


@router.put("/strategies/{sid}/research")
def update_research_note(sid: int, body: ResearchNoteBody, session: Session = Depends(session_dep)):
    _check_industries(body.research_industries)
    s = _get(session, sid)
    return service.strategy_public(service.set_research_note(session, s, body.hypothesis, body.reason,
                                                             body.research_industries, body.source))


@router.get("/strategies/{sid}/versions")
def strategy_versions(sid: int, session: Session = Depends(session_dep)):
    _get(session, sid)
    return {"versions": service.versions(session, sid)}


@router.post("/strategies/{sid}/restore/{version}")
def restore_version(sid: int, version: int, session: Session = Depends(session_dep)):
    s = _get(session, sid)
    v = next((x for x in service.versions(session, sid) if x["version"] == version), None)
    if v is None:
        raise HTTPException(404, "找不到該版本")
    service.update(session, s, v["name"], v["description"], v["definition"], f"還原自第 {version} 版")
    return service.strategy_public(s)


def _compact(r: dict) -> dict:
    """Results stored with a run: keep leaf outcomes, drop bulky raw inputs."""
    out = dict(r)
    out["conditions"] = [{k: c[k] for k in ("id", "label", "type", "weight", "status", "satisfaction", "negated",
                                            "missing_as_fail")}
                         | {"left_value": c["left"]["value"], "left_description": c["left"]["description"],
                            "right_value": (c["right"] or {}).get("value"), "unit": c["left"]["unit"],
                            "reason": c["left"]["reason"] or (c["right"] or {}).get("reason")}
                         for c in r["conditions"]]
    return out


@router.post("/strategies/{sid}/run")
def run_strategy(sid: int, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    s = _get(session, sid)
    d, validation = parse_definition(s.definition, ds)
    res = screen(ds, d)
    summary = {"counts": res["counts"], "universe_size": res["universe_size"],
               "condition_stats": res["condition_stats"], "validation": validation}
    run = AnalysisRun(strategy_id=s.id, strategy_name=s.name, strategy_version=s.version, definition=s.definition,
                      summary=summary, results=[_compact(r) for r in res["results"]],
                      dataset_label=("模擬資料 " if ds.is_simulated else f"{source_label(ds.source)} ") +
                      f"FY{ds.summary()['latest_annual']} / {ds.summary()['latest_quarter']}")
    session.add(run)
    session.commit()
    return _run_public(run, with_results=True)


def _run_public(run: AnalysisRun, with_results: bool) -> dict:
    out = {"id": run.id, "strategy_id": run.strategy_id, "strategy_name": run.strategy_name,
           "strategy_version": run.strategy_version, "run_at": run.run_at.isoformat(), "summary": run.summary,
           "dataset_label": run.dataset_label}
    if with_results:
        out["results"] = run.results
        out["definition"] = run.definition
    else:
        top = [r for r in run.results if r["classification"] in ("full", "partial")][:5]
        out["top"] = [{"code": r["code"], "name": r["name"], "score": r["score"],
                       "classification": r["classification"]} for r in top]
    return out


@router.get("/runs")
def list_runs(strategy_id: int | None = None, limit: int = 50, session: Session = Depends(session_dep)):
    q = select(AnalysisRun).order_by(AnalysisRun.id.desc()).limit(min(limit, 200))
    if strategy_id is not None:
        q = q.where(AnalysisRun.strategy_id == strategy_id)
    return {"runs": [_run_public(r, with_results=False) for r in session.scalars(q).all()]}


@router.get("/runs/{rid}")
def get_run(rid: int, session: Session = Depends(session_dep)):
    run = session.get(AnalysisRun, rid)
    if run is None:
        raise HTTPException(404, "找不到分析紀錄")
    return _run_public(run, with_results=True)


@router.delete("/runs/{rid}", status_code=204)
def delete_run(rid: int, session: Session = Depends(session_dep)):
    run = session.get(AnalysisRun, rid)
    if run is None:
        raise HTTPException(404, "找不到分析紀錄")
    session.delete(run)
    session.commit()
