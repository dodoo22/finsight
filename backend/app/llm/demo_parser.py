"""Demo-mode intent parser (no API key). Rule-based, NOT AI — the UI labels it as such.

Handles the common sentence patterns from the product brief so the whole flow (parse → clarify →
confirm → run) can be exercised offline. Output format is identical to the LLM path (flat
conditions + clarifications), so it goes through the same conversion and validation.
"""

from __future__ import annotations

import re

CN_NUM = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

ALIASES: list[tuple[str, str]] = [
    ("roic", "roic"), ("roe", "roe"), ("roa", "roa"), ("股東權益報酬率", "roe"), ("資產報酬率", "roa"),
    ("毛利率", "gross_margin"), ("營業利益率", "operating_margin"), ("營益率", "operating_margin"),
    ("淨利率", "net_margin"), ("負債比率", "debt_ratio"), ("負債比", "debt_ratio"), ("流動比率", "current_ratio"),
    ("速動比率", "quick_ratio"), ("本益比", "pe"), ("pe", "pe"), ("股價淨值比", "pb"), ("pb", "pb"),
    ("殖利率", "dividend_yield"), ("營收成長率", "revenue_growth"), ("營收年增率", "revenue_growth"),
    ("淨利成長率", "net_income_growth"), ("eps成長率", "eps_growth"), ("eps", "eps"),
    ("利息保障倍數", "interest_coverage"), ("自由現金流量率", "fcf_margin"), ("權益乘數", "equity_multiplier"),
]
GE = r"(?:大於等於|大於或等於|至少|不低於|不少於|>=|≥|以上)"
GT = r"(?:大於|高於|超過|>)"
LE = r"(?:小於等於|小於或等於|不高於|不超過|不大於|<=|≤|以下|以內)"
LT = r"(?:小於|低於|<)"


def _blank(**kw) -> dict:
    base = {"label": "", "kind": "compare", "type": "hard", "weight": 1, "metric": None, "expression": None,
            "frequency": "annual", "transform": "value", "periods": None, "operator": None, "right_type": None,
            "value": None, "upper": None, "benchmark": None, "percentile": None, "benchmark_periods": None,
            "multiplier": None, "right_metric": None, "direction": None, "trend_periods": None, "min_count": None,
            "group": None, "rationale": "示範模式關鍵字解析"}
    base.update(kw)
    return base


def _years(s: str, default: int) -> int:
    m = re.search(r"近\s*(\d+|[一二兩三四五六七八九十])\s*年", s)
    if not m:
        return default
    t = m.group(1)
    return int(t) if t.isdigit() else CN_NUM[t]


def _soft(s: str) -> dict:
    if re.search(r"最好|偏好|加分|盡量|希望", s):
        return {"type": "soft", "weight": 2}
    return {}


def demo_parse(text: str) -> dict:
    clauses = [c.strip() for c in re.split(r"[，。；;\n,]|並且|而且|同時", text) if c.strip()]
    conditions: list[dict] = []
    groups: list[dict] = []
    clar: list[dict] = []
    unsupported: list[str] = []
    gi = 0

    for raw in clauses:
        s = raw.lower().replace(" ", "")
        hit = True
        n = _years(s, 5)
        if re.search(r"營收.*穩定成長|穩定成長.*營收", s):
            clar.append({"question": "「營收穩定成長」可能有多種解釋，您指的是哪一種？", "options": [
                {"label": f"近 {n} 年每年營收均成長", "description": f"最近 {n} 次年增都必須為正（需 {n + 1} 年資料）",
                 "group_logic": "AND", "group_negate": False,
                 "conditions": [_blank(label=f"近 {n} 年營收每年成長", kind="trend", metric="revenue",
                                       direction="increasing", trend_periods=n)]},
                {"label": f"近 {n} 年營收 CAGR ≥ 8%", "description": "看整體複合成長率，允許個別年度波動",
                 "group_logic": "AND", "group_negate": False,
                 "conditions": [_blank(label=f"營收 {n} 年 CAGR ≥ 8%", metric="revenue", transform="cagr", periods=n,
                                       operator=">=", right_type="constant", value=8)]},
                {"label": "營收成長率波動低", "description": f"近 {n} 年營收成長率標準差 ≤ 8 個百分點，且平均成長率 > 0",
                 "group_logic": "AND", "group_negate": False,
                 "conditions": [
                     _blank(label=f"營收成長率 {n} 年標準差 ≤ 8", metric="revenue_growth", transform="stdev", periods=n,
                            operator="<=", right_type="constant", value=8),
                     _blank(label=f"營收成長率 {n} 年平均 > 0", metric="revenue_growth", transform="mean", periods=n,
                            operator=">", right_type="constant", value=0)]},
            ]})
        elif re.search(r"營收.*(持續|每年|連續).*成長", s):
            conditions.append(_blank(label=f"近 {n} 年營收每年成長", kind="trend", metric="revenue",
                                     direction="increasing", trend_periods=n, **_soft(s)))
        elif re.search(r"毛利率.*(不能|不可|不得|沒有).*(持續|連續).*(下降|下滑|衰退)", s):
            n = _years(s, 3)
            key = f"grp{gi}"
            gi += 1
            groups.append({"key": key, "label": f"毛利率不可連續 {n} 年下降", "logic": "AND", "negate": True})
            conditions.append(_blank(label=f"毛利率近 {n} 次皆下降", kind="trend", metric="gross_margin",
                                     direction="decreasing", trend_periods=n, group=key))
        elif re.search(r"(營業)?現金流.*(持續|每年|皆|都).*(為)?正", s) or re.search(r"營業現金流.*為正", s):
            conditions.append(_blank(label=f"近 {n} 年營業現金流皆為正", metric="operating_cash_flow", transform="min",
                                     periods=n, operator=">", right_type="constant", value=0, **_soft(s)))
        elif re.search(r"槓桿", s) and re.search(r"roe|股東權益報酬", s):
            m = re.search(r"(\d+(?:\.\d+)?)\s*%", s)
            if m:
                conditions.append(_blank(label=f"ROE ≥ {m.group(1)}%", metric="roe", operator=">=",
                                         right_type="constant", value=float(m.group(1))))
            clar.append(_leverage_question())
        elif re.search(r"(不能|不可|不得|不要).*(單純|只|主要)?.*(依靠|靠).*槓桿", s):
            clar.append(_leverage_question())
        elif re.search(r"負債比.*(同產業|同業|產業)", s):
            bm = "industry_median" if "中位" in s else "industry_mean"
            conditions.append(_blank(label=f"負債比率不高於{'同產業中位數' if bm == 'industry_median' else '同產業平均'}",
                                     metric="debt_ratio", operator="<=", right_type="benchmark", benchmark=bm, **_soft(s)))
        elif re.search(r"本益比.*(歷史|過去|自身)", s):
            clar.append({"question": "「本益比不能明顯高於自身歷史水準」的「明顯」要如何定義？", "options": [
                {"label": f"不高於過去 {n} 年中位數", "description": "最嚴格，本益比 ≤ 歷史中位數 × 1.0",
                 "group_logic": "AND", "group_negate": False,
                 "conditions": [_blank(label=f"本益比 ≤ 過去 {n} 年中位數", metric="pe", operator="<=",
                                       right_type="benchmark", benchmark="self_history_median", benchmark_periods=n,
                                       multiplier=1.0)]},
                {"label": f"不超過過去 {n} 年中位數的 1.2 倍", "description": "容許 20% 溢價",
                 "group_logic": "AND", "group_negate": False,
                 "conditions": [_blank(label=f"本益比 ≤ 過去 {n} 年中位數 × 1.2", metric="pe", operator="<=",
                                       right_type="benchmark", benchmark="self_history_median", benchmark_periods=n,
                                       multiplier=1.2)]},
                {"label": f"不超過過去 {n} 年最高值", "description": "只排除評價創歷史新高的公司",
                 "group_logic": "AND", "group_negate": False,
                 "conditions": [_blank(label=f"本益比 ≤ 過去 {n} 年最大值", metric="pe", operator="<=",
                                       right_type="benchmark", benchmark="self_history_max", benchmark_periods=n,
                                       multiplier=1.0)]},
            ]})
        elif re.search(r"業外", s):
            clar.append({"question": "「獲利主要來自一次性業外收益」要用多高的業外占比來判斷？", "options": [
                {"label": f"業外損益 < 稅前淨利的 {v}%", "description": d, "group_logic": "AND", "group_negate": False,
                 "conditions": [_blank(label=f"業外損益占稅前淨利 < {v}%", metric="non_operating_ratio", operator="<",
                                       right_type="constant", value=v)]}
                for v, d in ((20, "嚴格：本業需貢獻八成以上獲利"), (30, "適中"), (50, "寬鬆：只排除業外過半者"))
            ]})
            unsupported.append("系統無法辨識「一次性」與「經常性」業外收益（財報未拆分），僅能以業外損益占比近似")
        else:
            hit = _generic(s, conditions)
        if not hit:
            unsupported.append(f"示範模式無法解析：「{raw}」。請改用條件編輯器，或設定 Claude API Key 啟用 AI 解析。")

    understanding = (f"示範模式解析出 {len(conditions)} 項條件"
                     + (f"，另有 {len(clar)} 個需要您確認的問題" if clar else "") + "。")
    return {"understanding": understanding, "suggested_name": "自訂分析策略", "root_logic": "AND",
            "conditions": conditions, "groups": groups, "clarifications": clar, "unsupported": unsupported}


def _leverage_question() -> dict:
    return {"question": "「ROE 不能單純依靠高財務槓桿」要用哪一種方式判斷？", "options": [
        {"label": "權益乘數 ≤ 2.5", "description": "總資產 ÷ 股東權益不超過 2.5 倍（約等於負債比率 ≤ 60%）",
         "group_logic": "AND", "group_negate": False,
         "conditions": [_blank(label="權益乘數 ≤ 2.5", metric="equity_multiplier", operator="<=", right_type="constant",
                               value=2.5)]},
        {"label": "ROA ≥ 8%", "description": "資產本身的報酬率夠高，ROE 不是靠放大槓桿",
         "group_logic": "AND", "group_negate": False,
         "conditions": [_blank(label="ROA ≥ 8%", metric="roa", operator=">=", right_type="constant", value=8)]},
        {"label": "兩者擇一即可", "description": "權益乘數 ≤ 2.5 或 ROA ≥ 8%（OR 群組）",
         "group_logic": "OR", "group_negate": False,
         "conditions": [
             _blank(label="權益乘數 ≤ 2.5", metric="equity_multiplier", operator="<=", right_type="constant", value=2.5),
             _blank(label="ROA ≥ 8%", metric="roa", operator=">=", right_type="constant", value=8)]},
    ]}


def _generic(s: str, conditions: list[dict]) -> bool:
    for alias, key in ALIASES:
        if alias not in s:
            continue
        rest = s[s.index(alias) + len(alias):]
        for pat, op in ((GE, ">="), (GT, ">"), (LE, "<="), (LT, "<")):
            m = re.search(pat + r"\s*(-?\d+(?:\.\d+)?)\s*(%|倍|元)?", rest) or \
                re.search(r"(-?\d+(?:\.\d+)?)\s*(%|倍|元)?\s*" + pat, rest)
            if m:
                v = float(m.group(1))
                quarterly = "季" in s
                unit = m.group(2) or ""
                conditions.append(_blank(label=f"{alias.upper() if alias.isascii() else alias} {op} {v:g}{unit}",
                                         metric=key, operator=op, right_type="constant", value=v,
                                         frequency="quarterly" if quarterly and key != "dividend_yield" else "annual",
                                         **_soft(s)))
                return True
    return False
