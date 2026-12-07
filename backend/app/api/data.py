"""Data-source management: which dataset the app analyses, and FinMind imports."""

from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import session_dep
from app.config import get_settings
from app.data import finmind
from app.data.sources import SOURCE_LABELS, get_active_source, set_active_source
from app.models import Company, FinancialStatement

router = APIRouter(prefix="/api/data", tags=["data"])

_job_lock = threading.Lock()
_job: dict = {"running": False, "result": None, "progress": []}


def _source_stats(session: Session) -> list[dict]:
    out = []
    for key, label in SOURCE_LABELS.items():
        n = session.scalar(select(func.count()).select_from(Company).where(Company.data_source == key)) or 0
        latest = session.execute(
            select(func.max(FinancialStatement.fiscal_year)).join(Company)
            .where(Company.data_source == key, FinancialStatement.period_type == "annual")).scalar()
        out.append({"key": key, "label": label, "company_count": n, "latest_annual": latest})
    return out


@router.get("/sources")
def sources(session: Session = Depends(session_dep)):
    return {"active": get_active_source(session), "sources": _source_stats(session),
            "finmind": {"token_configured": bool(get_settings().finmind_token), "default_codes": finmind.DEFAULT_CODES,
                        "job": _job}}


class ActiveBody(BaseModel):
    source: str


@router.put("/source")
def set_source(body: ActiveBody, session: Session = Depends(session_dep)):
    if body.source not in SOURCE_LABELS:
        raise HTTPException(422, "未知的資料來源")
    stats = {s["key"]: s for s in _source_stats(session)}
    if stats[body.source]["company_count"] == 0:
        raise HTTPException(409, "此資料來源尚無資料，請先匯入")
    set_active_source(session, body.source)
    return {"active": body.source}


class ImportBody(BaseModel):
    codes: list[str] = Field(default_factory=list, max_length=200)
    refresh: bool = False


@router.post("/finmind/import", status_code=202)
def start_import(body: ImportBody):
    codes = [c.strip() for c in body.codes if c.strip().isalnum()] or finmind.DEFAULT_CODES
    with _job_lock:
        if _job["running"]:
            raise HTTPException(409, "已有匯入工作進行中")
        _job.update(running=True, result=None, progress=[])

    def run():
        try:
            res = finmind.import_companies(codes, refresh=body.refresh, log=lambda m: _job["progress"].append(m))
        except Exception as e:  # surface any failure to the UI instead of losing it in a thread
            res = {"status": "error", "message": f"匯入失敗：{e}"}
        with _job_lock:
            _job.update(running=False, result=res)

    threading.Thread(target=run, daemon=True).start()
    return {"started": True, "codes": codes}
