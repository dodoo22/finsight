"""Shared test setup: tests never call a real LLM, whatever keys sit in the developer's .env."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "gemini_api_key", "")
    monkeypatch.setattr(s, "anthropic_api_key", "")
    monkeypatch.setattr(s, "llm_provider", "")
