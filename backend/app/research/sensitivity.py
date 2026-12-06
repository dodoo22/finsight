"""Phase 3 extension point — sensitivity / robustness analysis (first, minimal implementation).

``weight_sensitivity`` perturbs each soft-condition weight by ±``delta`` (relative) and reports how
the top-N ranking changes. This re-uses the leaf results already computed by the rule engine, so it
is cheap. Preference learning, preference uncertainty and adaptive elicitation (see PLAN.md, Phase 3)
will plug in here behind the same inputs: a StrategyDefinition + the engine's leaf results.
"""

from __future__ import annotations

from app.rules.engine import RuleEngine


def _score(leaves, weights: dict[str, float]) -> float | None:
    scored = [(weights[l.id], l.satisfaction) for l in leaves if l.type == "soft" and l.satisfaction is not None
              and l.status != "missing"]
    tw = sum(w for w, _ in scored)
    if tw <= 0:
        return None
    return 100 * sum(w * s for w, s in scored) / tw


def weight_sensitivity(engine: RuleEngine, top_n: int = 10, delta: float = 0.5) -> dict:
    codes = [c for c in engine.universe() if engine.hard_status(c) == "pass"]
    soft = [c for c in engine.conditions if c.type == "soft"]
    if not soft or not codes:
        return {"available": False, "reason": "需要至少一個軟性條件與一家通過硬性條件的公司", "scenarios": []}
    leaves = {c: [engine.evaluate_leaf(cond, c) for cond in engine.conditions] for c in codes}
    base_w = {c.id: c.weight for c in soft}

    def ranking(weights):
        sc = [(code, _score(leaves[code], weights)) for code in codes]
        sc = [x for x in sc if x[1] is not None]
        sc.sort(key=lambda x: (-x[1], x[0]))
        return [c for c, _ in sc]

    base = ranking(base_w)
    base_top = set(base[:top_n])
    scenarios = []
    for cond in soft:
        for factor in (1 - delta, 1 + delta):
            w = dict(base_w)
            w[cond.id] = cond.weight * factor
            r = ranking(w)
            top = set(r[:top_n])
            scenarios.append({
                "condition_id": cond.id, "label": engine.default_label(cond), "factor": factor,
                "overlap": len(top & base_top) / max(1, len(base_top)),
                "entered": sorted(top - base_top), "left": sorted(base_top - top),
            })
    stable = sorted(set.intersection(*[set(ranking({**base_w, s['condition_id']: base_w[s['condition_id']] * s['factor']})[:top_n])
                                       for s in scenarios] + [base_top]))
    return {"available": True, "top_n": top_n, "delta": delta, "base_top": base[:top_n],
            "robust_members": stable, "scenarios": scenarios}
