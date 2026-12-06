from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import dataset_dep, session_dep
from app.indicators.dataset import Dataset
from app.models import AnalysisRun, Strategy, WatchlistItem
from app.research import logger
from app.screening.ranking import key_metrics, risk_flags

router = APIRouter(prefix="/api", tags=["user"])


# ------------------------------------------------------------------ watchlist
class WatchBody(BaseModel):
    code: str
    note: str = ""


@router.get("/watchlist")
def get_watchlist(ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    items = session.scalars(select(WatchlistItem).order_by(WatchlistItem.added_at.desc())).all()
    out = []
    for it in items:
        c = ds.companies.get(it.code)
        if c is None:
            continue
        out.append({**c.info(), "note": it.note, "added_at": it.added_at.isoformat(),
                    "key_metrics": key_metrics(ds, it.code), "risk_flags": risk_flags(ds, it.code)})
    return {"items": out}


@router.post("/watchlist", status_code=201)
def add_watch(body: WatchBody, ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    if body.code not in ds.companies:
        raise HTTPException(404, "找不到公司")
    item = session.get(WatchlistItem, body.code)
    if item is None:
        session.add(WatchlistItem(code=body.code, note=body.note))
    else:
        item.note = body.note
    session.commit()
    return {"ok": True}


@router.delete("/watchlist/{code}", status_code=204)
def remove_watch(code: str, session: Session = Depends(session_dep)):
    item = session.get(WatchlistItem, code)
    if item is not None:
        session.delete(item)
        session.commit()


# ------------------------------------------------------------------ dashboard
@router.get("/dashboard")
def dashboard(ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    strategies = session.scalars(select(Strategy).order_by(Strategy.updated_at.desc())).all()
    runs = session.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc()).limit(8)).all()
    latest_by_strategy = {}
    for r in session.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc())).all():
        if r.strategy_id is not None and r.strategy_id not in latest_by_strategy:
            latest_by_strategy[r.strategy_id] = r
    watch = session.scalars(select(WatchlistItem).order_by(WatchlistItem.added_at.desc()).limit(8)).all()
    latest = runs[0] if runs else None
    return {
        "dataset": ds.summary(),
        "strategies": [{"id": s.id, "name": s.name, "description": s.description, "version": s.version,
                        "updated_at": s.updated_at.isoformat(),
                        "last_run": None if s.id not in latest_by_strategy else {
                            "id": latest_by_strategy[s.id].id, "run_at": latest_by_strategy[s.id].run_at.isoformat(),
                            "counts": latest_by_strategy[s.id].summary.get("counts")}}
                       for s in strategies],
        "recent_runs": [{"id": r.id, "strategy_id": r.strategy_id, "strategy_name": r.strategy_name,
                         "strategy_version": r.strategy_version, "run_at": r.run_at.isoformat(),
                         "counts": r.summary.get("counts")} for r in runs],
        "latest_run": None if latest is None else {
            "id": latest.id, "strategy_name": latest.strategy_name, "run_at": latest.run_at.isoformat(),
            "counts": latest.summary.get("counts"),
            "top": [{"code": x["code"], "name": x["name"], "industry": x["industry"], "score": x["score"],
                     "classification": x["classification"], "match_ratio": x["match_ratio"]}
                    for x in latest.results if x["classification"] in ("full", "partial")][:8]},
        "watchlist": [{**ds.companies[w.code].info(), "key_metrics": key_metrics(ds, w.code)}
                      for w in watch if w.code in ds.companies],
    }


# ------------------------------------------------------------------ research logging
class ResearchSettingsBody(BaseModel):
    consent: bool


class EventBody(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    event_type: str
    payload: dict = Field(default_factory=dict)


@router.get("/settings/research")
def get_research(session: Session = Depends(session_dep)):
    s = logger.research_settings(session)
    return {"consent": bool(s.get("consent")), "stats": logger.stats(session)}


@router.put("/settings/research")
def put_research(body: ResearchSettingsBody, session: Session = Depends(session_dep)):
    s = logger.research_settings(session)
    s["consent"] = body.consent
    logger.set_setting(session, "research", s)
    return {"consent": body.consent, "stats": logger.stats(session)}


@router.post("/research/events")
def post_event(body: EventBody, session: Session = Depends(session_dep)):
    try:
        stored = logger.log_event(session, body.session_id, body.event_type, body.payload)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"stored": stored}


@router.get("/research/export")
def export(fmt: str = "json", session: Session = Depends(session_dep)):
    body, media = logger.export_events(session, "csv" if fmt == "csv" else "json")
    ext = "csv" if fmt == "csv" else "json"
    return Response(content=body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="research_events.{ext}"'})


@router.delete("/research/events")
def delete_events(session: Session = Depends(session_dep)):
    return {"deleted": logger.delete_events(session)}
