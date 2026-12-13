"""混合評分（mixed score）：數個既有項目在「固定母體」內的平均名次百分位，依固定權重加總。

只用於研究腳本（scripts/research/mixed_score_backtest.py），不屬於網站功能。這裡只有純函式：
不讀資料庫、不接觸後續報酬；選股、回測與 Rank IC 一律交給 app.lab.industry 的既有函式。

- 百分位 = 平均名次 ÷ n（n = 固定母體家數），與 pandas `rank(method="average", pct=True)` 相同；
  同值取平均名次；所有組成訊號都是數值越高越好（名次越大、百分位越高）。
- 以分數（Fraction）精確計算，數學上相等的混合分數在浮點數也完全相等，同分企業才會交給既有的
  確定性同分規則（依股票代號），不會因為浮點誤差而先後不同。
- 固定母體中任何企業缺少任一組成訊號 → 拋出 MissingComponent（不補 0、不補平均、不重新分配權重）。
"""
from __future__ import annotations

from fractions import Fraction


class MissingComponent(ValueError):
    """固定母體中有企業缺少混合評分的組成訊號。"""


def avg_rank_pct(values: dict[str, float]) -> dict[str, Fraction]:
    """code → 平均名次百分位（Fraction，0 < p ≤ 1）。values 不可含 None。"""
    items = sorted(values.items(), key=lambda kv: kv[1])
    n = len(items)
    out: dict[str, Fraction] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        rank = Fraction(i + 1 + j + 1, 2)  # average of 1-based ranks i+1 … j+1
        for k in range(i, j + 1):
            out[items[k][0]] = rank / n
        i = j + 1
    return out


def mixed_scores(components: dict[str, dict[str, float | None]], weights: dict[str, float],
                 pool: set[str]) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """components: 組成訊號 key → {code: 原始值}；weights: 組成訊號 key → 權重；pool: 固定母體。

    回傳 (code → 混合分數, 組成訊號 key → {code: 百分位})，只含 pool 內的企業。"""
    if set(components) != set(weights):
        raise ValueError("組成訊號與權重不一致")
    missing = {k: sorted(c for c in pool if components[k].get(c) is None) for k in components}
    missing = {k: v for k, v in missing.items() if v}
    if missing:
        raise MissingComponent(f"固定母體中有企業缺少組成訊號：{missing}")
    pct = {k: avg_rank_pct({c: components[k][c] for c in pool}) for k in components}
    w = {k: Fraction(weights[k]) for k in weights}
    score = {c: float(sum(w[k] * pct[k][c] for k in components)) for c in pool}
    return score, {k: {c: float(p) for c, p in v.items()} for k, v in pct.items()}
