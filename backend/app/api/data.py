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
    industries: list[str] = Field(default_factory=list, max_length=60)
    refresh: bool = False


def _catalog_infos() -> dict[str, dict]:
    """TaiwanStockInfo from the local cache (one request the first time)."""
    client = finmind.FinMindClient(get_settings().finmind_token, log=lambda *_: None)
    return finmind.company_info(client.get("TaiwanStockInfo"))


@router.get("/finmind/catalog")
def catalog(session: Session = Depends(session_dep)):
    """Industries available for import, with how many companies are already imported / cached locally."""
    try:
        infos = _catalog_infos()
    except (finmind.FinMindError, Exception) as e:  # noqa: BLE001 - surfaced to the UI
        raise HTTPException(503, f"無法取得 FinMind 公司清單：{e}")
    imported = set(session.scalars(select(Company.code).where(Company.data_source == finmind.SOURCE)).all())
    codes = finmind.all_company_codes(infos)
    by_ind: dict[str, dict] = {}
    for c in codes:
        ind = infos[c]["industry"]
        d = by_ind.setdefault(ind, {"industry": ind, "total": 0, "imported": 0, "cached": 0})
        d["total"] += 1
        d["imported"] += c in imported
        d["cached"] += all((finmind.CACHE_DIR / f"{ds}_{c}_{finmind.START_DATE}.json").exists()
                           for ds in ("TaiwanStockFinancialStatements", "TaiwanStockPrice"))
    return {"industries": sorted(by_ind.values(), key=lambda d: (-d["total"], d["industry"])),
            "total": len(codes), "imported": len(imported & set(codes)),
            "note": "金融保險業財報格式不同，不在清單中。已快取的公司重新匯入不會再向 FinMind 請求。"}


@router.post("/finmind/import", status_code=202)
def start_import(body: ImportBody):
    codes = [c.strip() for c in body.codes if c.strip().isalnum()]
    if body.industries:
        infos = _catalog_infos()
        wanted = set(body.industries)
        codes += [c for c in finmind.all_company_codes(infos) if infos[c]["industry"] in wanted and c not in codes]
    codes = codes or finmind.DEFAULT_CODES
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
