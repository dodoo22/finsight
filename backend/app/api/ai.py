from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import available_periods, dataset_dep
from app.config import get_settings
from app.indicators.dataset import Dataset
from app.llm.intent import parse_intent
from app.llm.provider import LLMError

router = APIRouter(prefix="/api/ai", tags=["ai"])


class ParseBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    history: list[dict] = Field(default_factory=list)


@router.get("/status")
def status():
    s = get_settings()
    return {"enabled": s.llm_enabled, "mode": "llm" if s.llm_enabled else "demo",
            "model": s.llm_model, "provider": s.llm_label,
            "message": None if s.llm_enabled else "未設定 GEMINI_API_KEY 或 ANTHROPIC_API_KEY：使用示範模式（規則式解析，非 AI）"}


@router.post("/parse")
def parse(body: ParseBody, ds: Dataset = Depends(dataset_dep)):
    """Natural language → draft rule nodes + clarification questions. Nothing is saved or executed."""
    try:
        return parse_intent(body.text, body.history, available_periods(ds))
    except LLMError as e:
        raise HTTPException(502, str(e)) from e
