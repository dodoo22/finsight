"""LLM provider interface. Swap models/vendors by implementing ``LLMProvider``.

The LLM is only used to (1) understand intent and (2) phrase summaries of already-computed facts.
It never computes financial numbers or scores.
"""

from __future__ import annotations

from typing import Protocol


class LLMError(RuntimeError):
    pass


class LLMProvider(Protocol):
    name: str
    model: str

    def complete_json(self, system: str, messages: list[dict], schema: dict, max_tokens: int = 16000) -> dict:
        """Return a JSON object conforming to ``schema``."""
        ...

    def complete_text(self, system: str, messages: list[dict], max_tokens: int = 4000) -> str:
        ...


def get_provider() -> LLMProvider | None:
    """Configured provider, or None (→ demo mode) when no API key is set."""
    from app.config import get_settings

    s = get_settings()
    if s.active_llm == "gemini":
        from app.llm.gemini_provider import GeminiProvider

        return GeminiProvider(api_key=s.gemini_api_key, model=s.gemini_model)
    if s.active_llm == "claude":
        from app.llm.claude_provider import ClaudeProvider

        return ClaudeProvider(api_key=s.anthropic_api_key, model=s.anthropic_model, effort=s.llm_effort)
    return None
