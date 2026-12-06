"""Interaction Manager — condition impact analysis and data-driven relaxation suggestions.

Everything here is computed from the actual dataset by re-running the rule engine; nothing is
guessed by an LLM. Suggestions are *proposals*: the API returns a ``patch`` that the frontend only
applies after the user confirms it. The strategy is never modified automatically.

Outputs
* individual: how many companies pass each hard condition on its own
* leave_one_out: how many companies pass all hard logic if that condition were removed
* conflicts: pairs of hard conditions that each have passers but have none in common
* suggestions: minimal threshold relaxations (constant thresholds), trend relaxations
  (min_count − 1) and condition removals, with before/after counts and the added companies
"""

from __future__ import annotations

import math
from itertools import combinations

from app.indicators.dataset import Dataset
from app.rules.engine import RuleEngine, compare_values, fmt_value, operand_unit
from app.rules.schema import CompareCondition, ConstantOperand, StrategyDefinition, TrendCondition

MAX_PAIR_CONDITIONS = 10
MAX_SUGGESTIONS = 12


def _nice_step(unit: str | None, magnitude: float) -> float:
    if unit == "percent":
        return 0.5
    if unit == "times":
        return 0.05 if magnitude < 5 else 0.5
    if magnitude == 0:
        return 1
    return 10 ** math.floor(math.log10(abs(magnitude)) - 1)


def _relaxed_threshold(value: float, op: str, unit: str | None) -> float:
    """Round the threshold just enough to include ``value`` (in the relaxing direction)."""
    step = _nice_step(unit, value)
    eps = 1e-9  # guard against float noise (9.9999999 must round to 10, not 9.5)
    if op in (">", ">="):
        t = math.floor(value / step + eps) * step
        if op == ">" and t >= value:
            t -= step
    else:
        t = math.ceil(value / step - eps) * step
        if op == "<" and t <= value:
            t += step
    return round(t, 6)


def analyze(ds: Dataset, definition: StrategyDefinition, engine: RuleEngine | None = None) -> dict:
    engine = engine or RuleEngine(ds, definition)
    codes = engine.universe()
    hard = [c for c in engine.conditions if c.type == "hard"]

    base_pass = {c for c in codes if engine.hard_status(c) == "pass"}
    names = {c: ds.companies[c].name for c in codes}

    individual = []
    leave_one_out = []
    passers: dict[str, set[str]] = {}
    for cond in hard:
        st = {"pass": 0, "fail": 0, "missing": 0}
        ps = set()
        for c in codes:
            s = engine.evaluate_leaf(cond, c).status
            st[s] += 1
            if s == "pass":
                ps.add(c)
        passers[cond.id] = ps
        individual.append({"id": cond.id, "label": engine.default_label(cond), **st,
                           "pass_rate": round(st["pass"] / len(codes), 4) if codes else 0})
        neutral = {cond.id: None}  # removed → neutral (correct under NOT groups too)
        without = {c for c in codes if engine.hard_status(c, neutral) == "pass"}
        leave_one_out.append({
            "id": cond.id, "label": engine.default_label(cond),
            "count_without": len(without), "added": len(without - base_pass),
        })

    conflicts = []
    for a, b in combinations(hard[:MAX_PAIR_CONDITIONS], 2):
        pa, pb = passers[a.id], passers[b.id]
        if pa and pb and not (pa & pb):
            conflicts.append({"ids": [a.id, b.id],
                              "labels": [engine.default_label(a), engine.default_label(b)],
                              "message": f"「{engine.default_label(a)}」與「{engine.default_label(b)}」各自有公司符合，但沒有任何公司同時符合"})

    suggestions = []
    for cond in hard:
        suggestions.extend(_suggest_for(engine, cond, codes, base_pass, names))
    # removal suggestions (largest effect first, only when they help)
    for lo in leave_one_out:
        if lo["added"] > 0:
            cond = next(c for c in hard if c.id == lo["id"])
            without = {c for c in codes if engine.hard_status(c, {cond.id: None}) == "pass"}
            suggestions.append({
                "kind": "remove", "condition_id": cond.id,
                "description": f"移除條件「{engine.default_label(cond)}」（或改為軟性條件）",
                "relative_change": 1.0, "before_count": len(base_pass), "after_count": len(without),
                "added": [{"code": c, "name": names[c]} for c in sorted(without - base_pass)],
                "patch": {"op": "set_type", "condition_id": cond.id, "type": "soft"},
            })
    suggestions.sort(key=lambda s: (s["relative_change"], -(s["after_count"] - s["before_count"])))

    ranked = sorted(leave_one_out, key=lambda x: -x["added"])
    most_restrictive = [x for x in ranked if x["added"] > 0][:3]
    return {
        "universe_size": len(codes),
        "pass_count": len(base_pass),
        "individual": individual,
        "leave_one_out": leave_one_out,
        "most_restrictive": most_restrictive,
        "conflicts": conflicts,
        "suggestions": suggestions[:MAX_SUGGESTIONS],
        "note": "所有數字皆由實際資料重新執行規則引擎計算；建議僅供參考，需經您確認才會套用到策略。",
    }


def _suggest_for(engine: RuleEngine, cond, codes, base_pass: set[str], names: dict[str, str]) -> list[dict]:
    out = []
    if engine.negated.get(cond.id):
        return out  # inside a NOT group the relaxing direction is inverted; not suggested automatically
    if isinstance(cond, CompareCondition) and isinstance(cond.right, ConstantOperand) \
            and cond.operator in (">", ">=", "<", "<="):
        unit = operand_unit(cond.left)
        orig = cond.right.value
        failing = []
        for c in codes:
            leaf = engine.evaluate_leaf(cond, c)
            if leaf.status == "fail" and leaf.left.value is not None:
                failing.append((abs(leaf.left.value - orig), leaf.left.value, c))
        failing.sort()
        seen_counts = set()
        for _, val, _c in failing[:25]:
            t = _relaxed_threshold(val, cond.operator, unit)
            overrides_cache = {}
            for c in codes:
                leaf = engine.evaluate_leaf(cond, c)
                if leaf.status == "missing":
                    continue
                overrides_cache[c] = "pass" if compare_values(leaf.left.value, cond.operator, t) else "fail"
            after = {c for c in codes if engine.hard_status(c, {cond.id: overrides_cache.get(c, "missing")}) == "pass"}
            gained = after - base_pass
            if not gained or len(after) in seen_counts:
                continue
            seen_counts.add(len(after))
            rel = abs(t - orig) / abs(orig) if orig else abs(t - orig)
            out.append({
                "kind": "threshold", "condition_id": cond.id,
                "description": f"將「{engine.default_label(cond)}」的門檻由 {fmt_value(orig, unit)} 調整為 {fmt_value(t, unit)}",
                "from": orig, "to": t, "relative_change": round(rel, 4),
                "before_count": len(base_pass), "after_count": len(after),
                "added": [{"code": c, "name": names[c]} for c in sorted(gained)],
                "patch": {"op": "set_threshold", "condition_id": cond.id, "value": t},
            })
            if len(out) >= 3:
                break
    elif isinstance(cond, TrendCondition):
        req = cond.min_count or cond.periods
        if req > 1:
            new_req = req - 1
            overrides = {}
            for c in codes:
                leaf = engine.evaluate_leaf(cond, c)
                if leaf.status == "missing":
                    overrides[c] = "missing"
                else:
                    overrides[c] = "pass" if leaf.detail.get("hits", 0) >= new_req else "fail"
            after = {c for c in codes if engine.hard_status(c, {cond.id: overrides[c]}) == "pass"}
            gained = after - base_pass
            if gained:
                out.append({
                    "kind": "trend", "condition_id": cond.id,
                    "description": f"將「{engine.default_label(cond)}」放寬為 {cond.periods} 次中至少 {new_req} 次符合",
                    "from": req, "to": new_req, "relative_change": round(1 / cond.periods, 4),
                    "before_count": len(base_pass), "after_count": len(after),
                    "added": [{"code": c, "name": names[c]} for c in sorted(gained)],
                    "patch": {"op": "set_min_count", "condition_id": cond.id, "value": new_req},
                })
    return out
