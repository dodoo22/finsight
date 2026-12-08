"""Gemini implementation of LLMProvider (Gemini API, REST via httpx — no extra SDK).

* Model defaults to ``gemini-3.8-flash`` (override with GEMINI_MODEL).
* Structured output via ``generationConfig.responseJsonSchema``; if the API rejects the schema we fall back to
  asking for JSON in the prompt. Either way the caller validates the result with its own schema and rule validator.
* The API key is read server-side only (``.env`` → GEMINI_API_KEY) and sent in the ``x-goog-api-key`` header,
  never in the URL and never to the browser.
"""

from __future__ import annotations

import json

import httpx

from app.llm.provider import LLMError

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class SchemaRejected(LLMError):
    pass


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-3.8-flash", timeout: float = 120.0,
                 transport: httpx.BaseTransport | None = None):
        self.model = model
        self.client = httpx.Client(base_url=BASE_URL, timeout=timeout, transport=transport,
                                   headers={"x-goog-api-key": api_key, "content-type": "application/json"})

    @staticmethod
    def _contents(messages: list[dict]) -> list[dict]:
        # Our messages use the Anthropic shape (role user/assistant, string content); Gemini calls the assistant "model".
        return [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": str(m["content"])}]}
                for m in messages]

    def _generate(self, system: str, messages: list[dict], max_tokens: int, schema: dict | None = None) -> str:
        config: dict = {"maxOutputTokens": max_tokens}
        if schema is not None:
            config["responseMimeType"] = "application/json"
            config["responseJsonSchema"] = schema
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": self._contents(messages),
                "generationConfig": config}
        try:
            r = self.client.post(f"/models/{self.model}:generateContent", json=body)
        except httpx.TimeoutException as e:
            raise LLMError("Gemini API 回應逾時，請稍後再試") from e
        except httpx.HTTPError as e:
            raise LLMError("無法連線到 Gemini API，請檢查網路") from e
        if r.status_code != 200:
            try:
                err = r.json().get("error", {})
            except ValueError:
                err = {}
            msg = str(err.get("message", ""))[:300]
            if r.status_code == 400 and "API key" in msg:
                raise LLMError("Gemini API 金鑰無效，請檢查 .env 的 GEMINI_API_KEY")
            if r.status_code == 400 and schema is not None:
                raise SchemaRejected(msg)
            if r.status_code in (401, 403):
                raise LLMError("Gemini API 金鑰無效或沒有權限，請檢查 .env 的 GEMINI_API_KEY")
            if r.status_code == 404:
                raise LLMError(f"找不到 Gemini 模型 {self.model}（可用 GEMINI_MODEL 指定）")
            if r.status_code == 429:
                raise LLMError("Gemini API 已達速率或額度上限，請稍後再試")
            raise LLMError(f"Gemini API 錯誤（{r.status_code}）{('：' + msg) if msg else ''}")
        data = r.json()
        block = (data.get("promptFeedback") or {}).get("blockReason")
        if block:
            raise LLMError(f"Gemini 拒絕處理此請求（{block}）")
        cands = data.get("candidates") or []
        if not cands:
            raise LLMError("Gemini 沒有回傳內容")
        cand = cands[0]
        reason = cand.get("finishReason")
        text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []) if not p.get("thought"))
        if reason == "MAX_TOKENS":
            raise LLMError("模型回應過長被截斷，請縮短需求描述後再試")
        if reason in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"):
            raise LLMError(f"Gemini 拒絕處理此請求（{reason}）")
        if not text.strip():
            raise LLMError("Gemini 沒有回傳內容")
        return text

    def complete_json(self, system: str, messages: list[dict], schema: dict, max_tokens: int = 16000) -> dict:
        try:
            text = self._generate(system, messages, max_tokens, schema)
        except SchemaRejected:
            instr = ("\n\n只輸出一個 JSON 物件（不要 Markdown、不要說明文字），必須符合此 JSON Schema：\n"
                     + json.dumps(schema, ensure_ascii=False))
            text = self._generate(system + instr, messages, max_tokens)
        text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError("模型回傳的 JSON 無法解析") from e

    def complete_text(self, system: str, messages: list[dict], max_tokens: int = 4000) -> str:
        return self._generate(system, messages, max_tokens)
