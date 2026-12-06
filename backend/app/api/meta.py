from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import dataset_dep, session_dep
from app.config import get_settings
from app.data.sources import DATA_SOURCES
from app.indicators.dataset import Dataset
from app.indicators.registry import CATEGORY_ORDER, METRICS, UNIT_LABEL
from app.models import DataSyncLog
from app.rules.schema import SCHEMA_VERSION, json_schema

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("/metrics")
def metrics():
    items = [m.public() for m in METRICS.values()]
    items.sort(key=lambda m: (CATEGORY_ORDER.index(m["category"]) if m["category"] in CATEGORY_ORDER else 99))
    return {"metrics": items, "categories": CATEGORY_ORDER, "units": UNIT_LABEL}


@router.get("/rule-schema")
def rule_schema():
    return {"version": SCHEMA_VERSION, "schema": json_schema()}


@router.get("/dataset")
def dataset_info(ds: Dataset = Depends(dataset_dep), session: Session = Depends(session_dep)):
    logs = session.scalars(select(DataSyncLog).order_by(DataSyncLog.id.desc()).limit(10)).all()
    s = get_settings()
    return {
        **ds.summary(),
        "sync_logs": [{"source": l.source, "status": l.status, "message": l.message, "record_count": l.record_count,
                       "finished_at": l.finished_at.isoformat()} for l in logs],
        "ai": {"enabled": s.llm_enabled, "model": s.anthropic_model if s.llm_enabled else None,
               "mode": "llm" if s.llm_enabled else "demo"},
        "sources": DATA_SOURCES,
    }
