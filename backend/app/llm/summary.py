"""Company / comparison summaries.

Two layers:
1. ``facts_*``: deterministic facts computed by the indicator engine (always available).
2. ``ai_summary``: optional LLM rephrasing of those facts only. The prompt forbids new numbers and
   investment advice; the facts used are returned alongside the text so every statement is traceable.
In demo mode a template summary (clearly labelled 規則式摘要) is produced instead.
"""

from __future__ import annotations

import json

from app.indicators.dataset import Dataset
from app.indicators.registry import METRICS
from app.llm.provider import get_provider
from app.rules.engine import fmt_value

FACT_METRICS = ["revenue_growth", "gross_margin", "operating_margin", "roe", "roa", "debt_ratio", "current_ratio",
                "operating_cash_flow", "free_cash_flow", "ocf_to_net_income", "non_operating_ratio", "pe", "pb",
                "dividend_yield"]

SYSTEM = """你是財報分析助理。你只能根據提供的 JSON 事實撰寫繁體中文摘要：
- 不得引入 JSON 中沒有的數字、事件或推測；每個數字都要原樣引用並註明期間。
- 資料缺漏只能說「資料不足」，不得解讀為表現不佳。
- 不得提供買進、賣出、目標價或任何投資建議；只描述財務特徵、優勢、風險與取捨。
- 若資料為模擬資料，第一句註明「（模擬資料）」。
- 3–6 句，條列或短段落皆可。"""


def facts_company(ds: Dataset, code: str) -> dict:
    c = ds.companies[code]
    i = ds.latest_index("annual")
    latest = ds.label_at("annual", i)
    facts = {"company": f"{c.name}（{c.code}）", "industry": c.industry, "period": latest,
             "is_simulated": c.is_simulated, "metrics": {}}
    for m in FACT_METRICS:
        p = ds.point(code, m, "annual", i)
        prev = ds.point(code, m, "annual", i - 1)
        peers = [ds.point(pc, m, "annual", i).value for pc in ds.peers(c.industry)]
        peers = sorted(v for v in peers if v is not None)
        med = peers[len(peers) // 2] if len(peers) >= 3 else None
        facts["metrics"][m] = {
            "name": METRICS[m].name,
            "unit": METRICS[m].unit,
            "value": None if p.value is None else round(p.value, 2),
            "previous": None if prev.value is None else round(prev.value, 2),
            "industry_median": None if med is None else round(med, 2),
            "missing_reason": p.reason,
        }
    return facts


def template_summary(facts: dict, risks: list[dict]) -> str:
    m = facts["metrics"]
    parts = []
    if facts["is_simulated"]:
        parts.append("（模擬資料）")

    def say(key):
        x = m[key]
        return fmt_value(x["value"], x["unit"]) if x["value"] is not None else "資料不足"

    parts.append(f"{facts['company']} 屬{facts['industry']}，{facts['period']} 年度營收成長率 {say('revenue_growth')}、"
                 f"毛利率 {say('gross_margin')}、ROE {say('roe')}。")
    strengths, weaknesses = [], []
    for key in ("roe", "gross_margin", "operating_margin", "current_ratio", "dividend_yield"):
        x = m[key]
        if x["value"] is not None and x["industry_median"] is not None:
            (strengths if x["value"] > x["industry_median"] else weaknesses).append(
                f"{x['name']}（{fmt_value(x['value'], x['unit'])}，同業中位數 {fmt_value(x['industry_median'], x['unit'])}）")
    for key in ("debt_ratio", "pe"):
        x = m[key]
        if x["value"] is not None and x["industry_median"] is not None:
            (strengths if x["value"] < x["industry_median"] else weaknesses).append(
                f"{x['name']}（{fmt_value(x['value'], x['unit'])}，同業中位數 {fmt_value(x['industry_median'], x['unit'])}）")
    if strengths:
        parts.append("相對同業較佳：" + "、".join(strengths[:3]) + "。")
    if weaknesses:
        parts.append("相對同業較弱：" + "、".join(weaknesses[:3]) + "。")
    if risks:
        parts.append("風險提醒：" + "；".join(r["message"] for r in risks[:3]) + "。")
    return "".join(parts)


def company_summary(ds: Dataset, code: str, risks: list[dict], use_ai: bool) -> dict:
    facts = facts_company(ds, code)
    provider = get_provider() if use_ai else None
    if provider is None:
        return {"mode": "template", "label": "規則式摘要（非 AI）", "text": template_summary(facts, risks),
                "facts": facts}
    text = provider.complete_text(SYSTEM, [{"role": "user", "content": json.dumps(
        {"facts": facts, "risk_flags": [r["message"] for r in risks]}, ensure_ascii=False)}], max_tokens=4000)
    return {"mode": "llm", "label": f"AI 摘要（{provider.model}，僅根據下列計算結果）", "text": text, "facts": facts}


def compare_summary(rows: list[dict], use_ai: bool) -> dict:
    """rows: [{code,name,metrics:{key:value}, strategy:{classification,score}}]"""
    provider = get_provider() if use_ai else None
    if provider is None:
        lines = []
        for key in ("roe", "revenue_growth", "gross_margin", "debt_ratio", "free_cash_flow", "pe", "dividend_yield"):
            vals = [(r["name"], r["metrics"].get(key)) for r in rows if r["metrics"].get(key) is not None]
            if len(vals) < 2:
                continue
            m = METRICS[key]
            best = (min if m.higher_is_better is False else max)(vals, key=lambda x: x[1])
            lines.append(f"{m.name}以{best[0]}較{'低' if m.higher_is_better is False else '高'}（{fmt_value(best[1], m.unit)}）")
        return {"mode": "template", "label": "規則式摘要（非 AI）",
                "text": "；".join(lines) + "。各公司優劣取決於您重視的條件，本摘要不構成投資建議。"}
    text = provider.complete_text(
        SYSTEM + "\n請比較各公司的取捨（例如成長 vs. 財務穩健），不要排名推薦。",
        [{"role": "user", "content": json.dumps(rows, ensure_ascii=False)}], max_tokens=4000)
    return {"mode": "llm", "label": f"AI 比較摘要（{provider.model}）", "text": text}
