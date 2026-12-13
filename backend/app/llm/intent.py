"""LLM Intent Parser — natural language → *draft* rule nodes + clarification questions.

The model returns a flat, strictly-typed structure (no recursion, so it fits structured output);
we convert it to rule-tree nodes, then every node goes through the same Pydantic schema and rule
validator as hand-written rules. Nothing is executed or saved here: the frontend shows the draft
and the user must confirm/edit it before running.
"""

from __future__ import annotations

import json
import uuid

from pydantic import ValidationError

from app.indicators.registry import METRICS
from app.llm.provider import LLMError, get_provider
from app.rules.schema import StrategyDefinition
from app.rules.validator import validate_definition

_NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}
_NULLABLE_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}
_NULLABLE_INT = {"anyOf": [{"type": "integer"}, {"type": "null"}]}


def _nullable_enum(values: list[str]) -> dict:
    return {"anyOf": [{"type": "string", "enum": values}, {"type": "null"}]}


FLAT_CONDITION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "label": {"type": "string", "description": "繁體中文，簡短描述此條件"},
        "kind": {"type": "string", "enum": ["compare", "trend"]},
        "type": {"type": "string", "enum": ["hard", "soft"]},
        "weight": {"type": "number"},
        "metric": _NULLABLE_STR,
        "expression": _NULLABLE_STR,
        "frequency": {"type": "string", "enum": ["annual", "quarterly"]},
        "transform": {"type": "string", "enum": ["value", "mean", "median", "min", "max", "stdev", "cagr", "change",
                                                  "pct_change"]},
        "periods": _NULLABLE_INT,
        "operator": _nullable_enum([">", ">=", "<", "<=", "between"]),
        "right_type": _nullable_enum(["constant", "benchmark", "metric"]),
        "value": _NULLABLE_NUM,
        "upper": _NULLABLE_NUM,
        "benchmark": _nullable_enum([
            "industry_mean", "industry_median", "industry_percentile", "market_mean", "market_median",
            "market_percentile", "self_history_mean", "self_history_median", "self_history_min", "self_history_max"]),
        "percentile": _NULLABLE_NUM,
        "benchmark_periods": _NULLABLE_INT,
        "multiplier": _NULLABLE_NUM,
        "right_metric": _NULLABLE_STR,
        "direction": _nullable_enum(["increasing", "decreasing", "non_decreasing", "non_increasing"]),
        "trend_periods": _NULLABLE_INT,
        "min_count": _NULLABLE_INT,
        "group": _NULLABLE_STR,
        "rationale": {"type": "string", "description": "為何這樣轉換（繁體中文）"},
    },
    "required": ["label", "kind", "type", "weight", "metric", "expression", "frequency", "transform", "periods",
                 "operator", "right_type", "value", "upper", "benchmark", "percentile", "benchmark_periods",
                 "multiplier", "right_metric", "direction", "trend_periods", "min_count", "group", "rationale"],
}

_COND_REF = {"$ref": "#/$defs/condition"}

PARSE_SCHEMA = {
    "$defs": {"condition": FLAT_CONDITION_SCHEMA},
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "understanding": {"type": "string"},
        "suggested_name": {"type": "string"},
        "root_logic": {"type": "string", "enum": ["AND", "OR"]},
        "conditions": {"type": "array", "items": _COND_REF},
        "groups": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"key": {"type": "string"}, "label": {"type": "string"},
                           "logic": {"type": "string", "enum": ["AND", "OR"]}, "negate": {"type": "boolean"}},
            "required": ["key", "label", "logic", "negate"]}},
        "clarifications": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "question": {"type": "string"},
                "options": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {"label": {"type": "string"}, "description": {"type": "string"},
                                   "conditions": {"type": "array", "items": _COND_REF},
                                   "group_logic": {"type": "string", "enum": ["AND", "OR"]},
                                   "group_negate": {"type": "boolean"}},
                    "required": ["label", "description", "conditions", "group_logic", "group_negate"]}},
            },
            "required": ["question", "options"]}},
        "unsupported": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["understanding", "suggested_name", "root_logic", "conditions", "groups", "clarifications",
                 "unsupported"],
}


def _metric_catalog() -> str:
    lines = []
    for m in METRICS.values():
        unit = {"percent": "%（百分點）", "times": "倍", "twd_k": "千元", "twd": "元", "shares_k": "千股", "days": "天"}[m.unit]
        freq = "年/季" if len(m.frequencies) == 2 else "僅年度"
        lines.append(f"- {m.key}: {m.name}，單位 {unit}，{freq}。{m.formula}")
    return "\n".join(lines)


SYSTEM_PROMPT = """你是「個人化財報分析系統」的意圖解析器。你的唯一工作是把使用者用自然語言描述的財報篩選準則，
轉換成系統規則引擎可執行的結構化條件草稿。數值計算、評分與篩選全部由程式完成，你不計算、不估計、不引用任何財務數字。

輸出規則：
1. 只能使用下列指標代碼（metric / right_metric）。若需求需要清單以外的資料，放進 unsupported 並說明原因，不要自創代碼。
   若可由清單指標組合，可在 expression 寫公式（只允許 + - * /、括號、abs/min/max/lag(運算式,k)、數字與指標代碼），此時 metric 為 null。
2. 百分比指標以「百分點」表示：ROE 15% → value 15（不是 0.15）。
3. kind=compare：left 由 metric/expression + frequency + transform + periods 決定；operator 搭配 right_type：
   constant → value（between 另填 upper）；benchmark → benchmark（percentile 類填 percentile；self_history 類填 benchmark_periods，可用 multiplier 表示「明顯高於」等倍數）；metric → right_metric。
   transform：value=單期；mean/median/min/max/stdev=最近 periods 期統計；cagr/change/pct_change=與 periods 期前比較（cagr 結果為 %）。
   「近 N 年皆為正」用 transform=min, periods=N, operator >, value 0。
4. kind=trend：direction + trend_periods（檢查最近 N 次變化，需 N+1 期資料）；min_count 為 null 代表每次都要符合。
   「不能持續下降」= 一個 negate=true 的群組包住「持續下降」的 trend 條件。
5. 「必須／不能／排除」→ type=hard；「最好／偏好／加分」→ type=soft，weight 依重要性 1–5。
6. 需要 OR 或 NOT 時，在 groups 定義群組（key 自訂），條件的 group 填該 key；其餘 group 為 null。
7. 需求有多種合理解釋（例如「穩定成長」「明顯高於」「高財務槓桿」「長期」）或缺少關鍵門檻時，**不要自行決定**：
   在 clarifications 提出問題，每個選項附上對應的完整條件，該部分不要放入 conditions。
8. frequency 預設 annual；使用者提到「季」「單季」「最新一季」時用 quarterly。
9. 不提供任何投資建議或買賣建議。label、rationale、understanding、question 一律使用繁體中文。
10. 所有 nullable 欄位不適用時填 null；weight 對 hard 條件填 1。

可用指標：
{catalog}
"""


def _cid() -> str:
    return "c" + uuid.uuid4().hex[:6]


def flat_to_node(fc: dict) -> dict:
    """Convert one flat condition (LLM / demo output) into a rule-tree node dict."""
    if fc.get("expression"):
        left = {"type": "formula", "expression": fc["expression"], "frequency": fc.get("frequency") or "annual",
                "transform": fc.get("transform") or "value", "periods": fc.get("periods"), "label": fc.get("label")}
    else:
        left = {"type": "metric", "metric": fc.get("metric") or "", "frequency": fc.get("frequency") or "annual",
                "transform": fc.get("transform") or "value", "periods": fc.get("periods")}
    base = {"id": _cid(), "label": fc.get("label"), "type": fc.get("type") or "hard",
            "weight": fc.get("weight") or 1, "note": fc.get("rationale")}
    if fc.get("kind") == "trend":
        left["transform"] = "value"
        left["periods"] = None
        return {**base, "kind": "trend", "left": left, "direction": fc.get("direction") or "increasing",
                "periods": fc.get("trend_periods") or 3, "min_count": fc.get("min_count")}
    rt = fc.get("right_type") or "constant"
    if rt == "benchmark":
        right = {"type": "benchmark", "benchmark": fc.get("benchmark") or "industry_median",
                 "percentile": fc.get("percentile"), "periods": fc.get("benchmark_periods"),
                 "multiplier": fc.get("multiplier") or 1.0}
    elif rt == "metric":
        right = {"type": "metric", "metric": fc.get("right_metric") or "", "frequency": left["frequency"]}
    else:
        right = {"type": "constant", "value": fc.get("value") if fc.get("value") is not None else 0}
    node = {**base, "kind": "compare", "left": left, "operator": fc.get("operator") or ">=", "right": right}
    if fc.get("upper") is not None:
        node["upper"] = fc["upper"]
    return node


def flats_to_nodes(flats: list[dict], groups: list[dict]) -> list[dict]:
    group_nodes: dict[str, dict] = {}
    out: list[dict] = []
    for g in groups:
        group_nodes[g["key"]] = {"kind": "group", "id": "g" + uuid.uuid4().hex[:6], "label": g.get("label"),
                                 "logic": g.get("logic", "AND"), "negate": bool(g.get("negate")), "children": []}
    placed = set()
    for fc in flats:
        node = flat_to_node(fc)
        gk = fc.get("group")
        if gk and gk in group_nodes:
            group_nodes[gk]["children"].append(node)
            if gk not in placed:
                out.append(group_nodes[gk])
                placed.add(gk)
        else:
            out.append(node)
    return out


def _validate_nodes(nodes: list[dict], available: dict[str, int]) -> tuple[list[dict], list[str], list[dict]]:
    """Validate each top-level node on its own; return (valid_nodes, problems, warnings)."""
    ok, problems, warnings = [], [], []
    for n in nodes:
        draft = {"root": {"kind": "group", "id": "root", "logic": "AND", "children": [n]}}
        res = validate_definition(draft, available)
        if res.valid:
            canon = StrategyDefinition.model_validate(draft).model_dump(mode="json")["root"]["children"][0]
            ok.append(canon)
            warnings.extend({"label": n.get("label"), "message": w.message} for w in res.warnings)
        else:
            problems.append(f"「{n.get('label') or '未命名條件'}」無法轉換：" + "；".join(e.message for e in res.errors[:3]))
    return ok, problems, warnings


def build_response(parsed: dict, available: dict[str, int], mode: str, model: str | None) -> dict:
    nodes = flats_to_nodes(parsed.get("conditions", []), parsed.get("groups", []))
    valid, problems, warnings = _validate_nodes(nodes, available)
    clarifications = []
    for qi, q in enumerate(parsed.get("clarifications", [])):
        opts = []
        for oi, o in enumerate(q.get("options", [])):
            onodes = flats_to_nodes(o.get("conditions", []), [])
            if o.get("group_negate") or (o.get("group_logic") == "OR" and len(onodes) > 1):
                onodes = [{"kind": "group", "id": "g" + uuid.uuid4().hex[:6], "label": o.get("label"),
                           "logic": o.get("group_logic", "AND"), "negate": bool(o.get("group_negate")),
                           "children": onodes}]
            ov, oprob, _ = _validate_nodes(onodes, available)
            opts.append({"id": f"q{qi}o{oi}", "label": o.get("label"), "description": o.get("description", ""),
                         "nodes": ov, "problems": oprob})
        clarifications.append({"id": f"q{qi}", "question": q.get("question"), "options": opts})
    return {
        "mode": mode,
        "model": model,
        "understanding": parsed.get("understanding", ""),
        "suggested_name": parsed.get("suggested_name", ""),
        "root_logic": parsed.get("root_logic", "AND"),
        "nodes": valid,
        "clarifications": clarifications,
        "unsupported": list(parsed.get("unsupported", [])) + problems,
        "warnings": warnings,
        "requires_confirmation": True,
        "notice": ("以下條件由 AI 根據您的描述產生，尚未套用。請逐項確認或修改後再執行分析。" if mode == "llm" else
                   "示範模式：未設定 Claude API Key，以下條件由關鍵字規則解析（非 AI），僅支援常見句型。請確認後再執行。"),
    }


def parse_intent(text: str, history: list[dict], available: dict[str, int]) -> dict:
    provider = get_provider()
    if provider is None:
        from app.llm.demo_parser import demo_parse

        return build_response(demo_parse(text), available, "demo", None)

    messages = []
    for h in history[-10:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": str(h["content"])[:4000]})
    messages.append({"role": "user", "content": text[:4000]})
    try:
        parsed = provider.complete_json(SYSTEM_PROMPT.format(catalog=_metric_catalog()), messages, PARSE_SCHEMA)
    except LLMError:
        raise
    except (ValidationError, json.JSONDecodeError) as e:  # pragma: no cover - defensive
        raise LLMError(f"AI 回應格式不正確：{e}") from e
    return build_response(parsed, available, "llm", provider.model)
