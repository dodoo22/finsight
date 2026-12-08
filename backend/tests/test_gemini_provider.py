"""GeminiProvider against a fake transport: request shape, JSON parsing, schema fallback, error mapping."""

import json

import httpx
import pytest

from app.config import Settings
from app.llm.gemini_provider import GeminiProvider
from app.llm.provider import LLMError


def _ok(text: str, reason: str = "STOP", thought: str | None = None) -> httpx.Response:
    parts = ([{"text": thought, "thought": True}] if thought else []) + [{"text": text}]
    return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": reason}]})


def _provider(handler):
    return GeminiProvider(api_key="test-key", model="gemini-test", transport=httpx.MockTransport(handler))


def test_json_request_shape_and_parse():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["key"] = req.headers.get("x-goog-api-key")
        seen["body"] = json.loads(req.content)
        return _ok('{"a": 1}', thought="thinking…")

    out = _provider(handler).complete_json("SYS", [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"},
                                                     {"role": "user", "content": "again"}], {"type": "object"})
    assert out == {"a": 1}  # thought parts are ignored
    assert seen["url"].endswith("/models/gemini-test:generateContent") and "key=" not in seen["url"]
    assert seen["key"] == "test-key"
    body = seen["body"]
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseJsonSchema"] == {"type": "object"}


def test_schema_rejected_falls_back_to_prompt_instruction():
    calls = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        calls.append(body)
        if "responseJsonSchema" in body["generationConfig"]:
            return httpx.Response(400, json={"error": {"code": 400, "message": "Invalid JSON schema", "status": "INVALID_ARGUMENT"}})
        return _ok('```json\n{"b": 2}\n```')

    assert _provider(handler).complete_json("SYS", [{"role": "user", "content": "x"}], {"type": "object"}) == {"b": 2}
    assert len(calls) == 2 and "JSON Schema" in calls[1]["systemInstruction"]["parts"][0]["text"]


@pytest.mark.parametrize("resp, msg", [
    (httpx.Response(400, json={"error": {"message": "API key not valid. Please pass a valid API key."}}), "金鑰無效"),
    (httpx.Response(403, json={"error": {"message": "denied"}}), "金鑰無效"),
    (httpx.Response(404, json={"error": {"message": "not found"}}), "找不到 Gemini 模型"),
    (httpx.Response(429, json={"error": {"message": "quota"}}), "速率或額度"),
    (_ok("partial", reason="MAX_TOKENS"), "截斷"),
    (_ok("x", reason="SAFETY"), "拒絕"),
    (httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}), "拒絕"),
])
def test_errors_are_mapped_to_readable_messages(resp, msg):
    with pytest.raises(LLMError, match=msg):
        _provider(lambda req: resp).complete_text("SYS", [{"role": "user", "content": "x"}])


def test_bad_json_is_an_llm_error():
    with pytest.raises(LLMError, match="JSON"):
        _provider(lambda req: _ok("not json")).complete_json("SYS", [{"role": "user", "content": "x"}], {"type": "object"})


def test_provider_selection():
    assert Settings(_env_file=None, gemini_api_key="g", anthropic_api_key="a").active_llm == "gemini"
    assert Settings(_env_file=None, gemini_api_key="g", anthropic_api_key="a", llm_provider="claude").active_llm == "claude"
    assert Settings(_env_file=None, anthropic_api_key="a").active_llm == "claude"
    assert Settings(_env_file=None, llm_provider="gemini", anthropic_api_key="a").active_llm is None
    s = Settings(_env_file=None, gemini_api_key="g")
    assert s.llm_enabled and s.llm_model == "gemini-3.8-flash" and s.llm_label == "Gemini"
    assert Settings(_env_file=None).llm_enabled is False
