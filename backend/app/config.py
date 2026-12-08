"""Application settings, read from environment variables / `.env`.

API keys are only ever read here, on the server. They are never sent to the frontend.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # SQLite by default; any SQLAlchemy URL works (e.g. postgresql+psycopg://...).
    database_url: str = f"sqlite:///{BACKEND_DIR / 'data' / 'finsight.db'}"

    # LLM. Which provider: "gemini" | "claude"; empty = whichever has a key (Gemini first).
    # No key at all -> demo mode (rule-based parser, clearly labelled as non-AI).
    llm_provider: str = ""
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"

    # Optional FinMind token (Phase 2 real-data import).
    finmind_token: str = ""

    # Random seed for the simulated dataset so it is reproducible.
    mock_seed: int = 20251231

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def active_llm(self) -> str | None:
        """The provider that will be used, or None (demo mode)."""
        keys = {"gemini": self.gemini_api_key.strip(), "claude": self.anthropic_api_key.strip()}
        want = self.llm_provider.strip().lower()
        if want in keys:
            return want if keys[want] else None
        return next((name for name, key in keys.items() if key), None)

    @property
    def llm_enabled(self) -> bool:
        return self.active_llm is not None

    @property
    def llm_model(self) -> str | None:
        return {"gemini": self.gemini_model, "claude": self.anthropic_model}.get(self.active_llm or "")

    @property
    def llm_label(self) -> str | None:
        return {"gemini": "Gemini", "claude": "Claude"}.get(self.active_llm or "")


@lru_cache
def get_settings() -> Settings:
    return Settings()
