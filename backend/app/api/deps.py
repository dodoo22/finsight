from __future__ import annotations

from collections.abc import Iterator

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import db
from app.indicators.dataset import Dataset, get_dataset
from app.rules.schema import StrategyDefinition
from app.rules.validator import validate_definition


def session_dep() -> Iterator[Session]:
    s = db.SessionLocal()
    try:
        yield s
    finally:
        s.close()


def dataset_dep() -> Dataset:
    return get_dataset()


def available_periods(ds: Dataset) -> dict[str, int]:
    return {f: len(p) for f, p in ds.periods.items()}


def parse_definition(raw: dict, ds: Dataset) -> tuple[StrategyDefinition, dict]:
    """Validate; raise 422 with structured issues if invalid. Returns (definition, validation)."""
    res = validate_definition(raw, available_periods(ds), ds.industries)
    if not res.valid or res.definition is None:
        raise HTTPException(status_code=422, detail={"message": "規則驗證失敗", "validation": res.public()})
    return res.definition, res.public()
