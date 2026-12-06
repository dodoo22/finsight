"""Built-in example strategies (seeded on first start; users can edit, duplicate or delete them)."""

from __future__ import annotations


def _m(metric, **kw):
    return {"type": "metric", "metric": metric, **kw}


def _c(v):
    return {"type": "constant", "value": v}


PRESETS: list[dict] = [
    {
        "name": "長期價值投資",
        "category": "value",
        "description": "獲利穩定、評價不高於自身歷史、穩定配息，並排除依賴業外收益的公司。",
        "definition": {
            "root": {"kind": "group", "id": "root", "logic": "AND", "children": [
                {"kind": "compare", "id": "c1", "label": "ROE ≥ 12%", "type": "hard",
                 "left": _m("roe"), "operator": ">=", "right": _c(12)},
                {"kind": "compare", "id": "c2", "label": "近 5 年皆獲利（淨利最小值 > 0）", "type": "hard",
                 "left": _m("net_income", transform="min", periods=5), "operator": ">", "right": _c(0)},
                {"kind": "compare", "id": "c3", "label": "本益比 ≤ 自身過去 5 年中位數 × 1.2", "type": "hard",
                 "left": _m("pe"), "operator": "<=",
                 "right": {"type": "benchmark", "benchmark": "self_history_median", "periods": 5, "multiplier": 1.2}},
                {"kind": "compare", "id": "c4", "label": "業外損益占稅前淨利 < 30%", "type": "hard",
                 "left": _m("non_operating_ratio"), "operator": "<", "right": _c(30)},
                {"kind": "compare", "id": "c5", "label": "現金殖利率 ≥ 4%", "type": "soft", "weight": 3,
                 "left": _m("dividend_yield"), "operator": ">=", "right": _c(4)},
                {"kind": "compare", "id": "c6", "label": "本益比 ≤ 同產業中位數", "type": "soft", "weight": 2,
                 "left": _m("pe"), "operator": "<=", "right": {"type": "benchmark", "benchmark": "industry_median"}},
                {"kind": "compare", "id": "c7", "label": "負債比率 < 50%", "type": "soft", "weight": 1,
                 "left": _m("debt_ratio"), "operator": "<", "right": _c(50)},
            ]},
        },
    },
    {
        "name": "高成長企業分析",
        "category": "growth",
        "description": "營收與獲利快速成長，毛利率未持續下滑。",
        "definition": {
            "root": {"kind": "group", "id": "root", "logic": "AND", "children": [
                {"kind": "compare", "id": "g1", "label": "營收 5 年 CAGR ≥ 15%", "type": "hard",
                 "left": _m("revenue", transform="cagr", periods=5), "operator": ">=", "right": _c(15)},
                {"kind": "trend", "id": "g2", "label": "近 3 年營收每年成長", "type": "hard",
                 "left": _m("revenue"), "direction": "increasing", "periods": 3},
                {"kind": "group", "id": "g3", "label": "毛利率不可連續 3 年下降", "logic": "AND", "negate": True,
                 "children": [
                     {"kind": "trend", "id": "g3a", "label": "毛利率近 3 次皆下降", "type": "hard",
                      "left": _m("gross_margin"), "direction": "decreasing", "periods": 3},
                 ]},
                {"kind": "compare", "id": "g4", "label": "最新季營收年增 ≥ 10%", "type": "soft", "weight": 2,
                 "left": _m("revenue_growth", frequency="quarterly"), "operator": ">=", "right": _c(10)},
                {"kind": "compare", "id": "g5", "label": "EPS 成長率 ≥ 20%", "type": "soft", "weight": 2,
                 "left": _m("eps_growth"), "operator": ">=", "right": _c(20)},
                {"kind": "compare", "id": "g6", "label": "ROE 高於同產業第 75 百分位", "type": "soft", "weight": 1,
                 "left": _m("roe"), "operator": ">=",
                 "right": {"type": "benchmark", "benchmark": "industry_percentile", "percentile": 75}},
            ]},
        },
    },
    {
        "name": "財務穩健型企業",
        "category": "quality",
        "description": "高 ROE 但不靠財務槓桿；負債比率低於同業，短期償債能力良好。",
        "definition": {
            "root": {"kind": "group", "id": "root", "logic": "AND", "children": [
                {"kind": "compare", "id": "q1", "label": "ROE ≥ 15%", "type": "hard",
                 "left": _m("roe"), "operator": ">=", "right": _c(15)},
                {"kind": "group", "id": "q2", "label": "ROE 不能單純依靠高財務槓桿", "logic": "OR", "children": [
                    {"kind": "compare", "id": "q2a", "label": "權益乘數 ≤ 2.5", "type": "hard",
                     "left": _m("equity_multiplier"), "operator": "<=", "right": _c(2.5)},
                    {"kind": "compare", "id": "q2b", "label": "ROA ≥ 8%", "type": "hard",
                     "left": _m("roa"), "operator": ">=", "right": _c(8)},
                ]},
                {"kind": "compare", "id": "q3", "label": "負債比率 < 同產業中位數", "type": "hard",
                 "left": _m("debt_ratio"), "operator": "<", "right": {"type": "benchmark", "benchmark": "industry_median"}},
                {"kind": "compare", "id": "q4", "label": "流動比率 ≥ 1.5 倍", "type": "soft", "weight": 2,
                 "left": _m("current_ratio"), "operator": ">=", "right": _c(1.5)},
                {"kind": "compare", "id": "q5", "label": "利息保障倍數 ≥ 10 倍", "type": "soft", "weight": 1,
                 "left": _m("interest_coverage"), "operator": ">=", "right": _c(10)},
            ]},
        },
    },
    {
        "name": "高現金流企業",
        "category": "cashflow",
        "description": "營業現金流持續為正、盈餘品質佳、自由現金流充沛。",
        "definition": {
            "root": {"kind": "group", "id": "root", "logic": "AND", "children": [
                {"kind": "compare", "id": "f1", "label": "近 5 年營業現金流皆為正", "type": "hard",
                 "left": _m("operating_cash_flow", transform="min", periods=5), "operator": ">", "right": _c(0)},
                {"kind": "compare", "id": "f2", "label": "營業現金流 ÷ 淨利（3 年平均）≥ 1", "type": "hard",
                 "left": _m("ocf_to_net_income", transform="mean", periods=3), "operator": ">=", "right": _c(1)},
                {"kind": "compare", "id": "f3", "label": "自由現金流量率 ≥ 8%", "type": "soft", "weight": 2,
                 "left": _m("fcf_margin"), "operator": ">=", "right": _c(8)},
                {"kind": "compare", "id": "f4", "label": "(營業現金流 − 資本支出) ÷ 總負債 ≥ 0.2", "type": "soft", "weight": 1,
                 "left": {"type": "formula", "expression": "(operating_cash_flow - capex) / total_liabilities",
                          "unit": "times", "label": "自由現金流 ÷ 總負債"},
                 "operator": ">=", "right": _c(0.2)},
            ]},
        },
    },
]
