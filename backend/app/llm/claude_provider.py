"""Claude implementation of LLMProvider (official Anthropic Python SDK).

* Model defaults to ``claude-opus-5-5`` (override with ANTHROPIC_MODEL).
* Structured output via ``output_config.format`` (JSON schema) — the response is still validated
  by our own Pydantic schema and rule validator afterwards.
* Server-side refusal fallbacks are enabled (``fallbacks="default"``).
* The API key is read server-side only (``.env``); it is never sent to the browser.
"""

from __future__ import annotations

import json

import anthropic

from app.llm.provider import LLMError

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class SchemaRejected(LLMError):
    pass


class ClaudeProvider:
    name = "claude"

    def __init__(self, api_key: str, model: str = "claude-opus-5-5", effort: str = "medium"):
        self.model = model
        self.effort = effort
        self.client = anthropic.Anthropic(api_key=api_key, timeout=120.0)

    def _create(self, system: str, messages: list[dict], max_tokens: int, output_format: dict | None = None):
        output_config: dict = {"effort": self.effort}
        if output_format is not None:
            output_config["format"] = output_format
        try:
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                thinking={"type": "adaptive"},
                output_config=output_config,
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as e:
            raise LLMError("Claude API 金鑰無效，請檢查 .env 的 ANTHROPIC_API_KEY") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMError("此 API 金鑰沒有權限使用指定模型") from e
        except anthropic.NotFoundError as e:
            raise LLMError(f"找不到模型 {self.model}") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Claude API 已達速率上限，請稍後再試") from e
        except anthropic.BadRequestError as e:
            if output_format is not None:
                raise SchemaRejected(e.message) from e
            raise LLMError(f"Claude API 請求格式錯誤：{e.message}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude API 錯誤（{e.status_code}）") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("無法連線到 Claude API，請檢查網路") from e
        if resp.stop_reason == "refusal":
            raise LLMError("模型拒絕處理此請求")
        if resp.stop_reason == "max_tokens":
            raise LLMError("模型回應過長被截斷，請縮短需求描述後再試")
        return resp

    @staticmethod
    def _text(resp) -> str:
        return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")

    def complete_json(self, system: str, messages: list[dict], schema: dict, max_tokens: int = 16000) -> dict:
        try:
            resp = self._create(system, messages, max_tokens, {"type": "json_schema", "schema": schema})
            text = self._text(resp)
        except SchemaRejected:
            # Fallback: ask for JSON in the prompt; the caller validates the result with its own schema anyway.
            instr = ("\n\n只輸出一個 JSON 物件（不要 Markdown、不要說明文字），必須符合此 JSON Schema：\n"
                     + json.dumps(schema, ensure_ascii=False))
            text = self._text(self._create(system + instr, messages, max_tokens))
            text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError("模型回傳的 JSON 無法解析") from e

    def complete_text(self, system: str, messages: list[dict], max_tokens: int = 4000) -> str:
        return self._text(self._create(system, messages, max_tokens))
