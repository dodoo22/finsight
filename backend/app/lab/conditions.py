"""Condition impact experiments: remove / re-threshold / loosen / re-type conditions and measure what changes.

Every variant is a modified *copy* of the strategy definition, validated again; the stored strategy is never
touched (the UI offers "save as a new strategy").
"""

from __future__ import annotations

import copy
from datetime import date

from app.indicators.dataset import Dataset
from app.lab import portfolio, stats
from app.lab.backtest import followup
from app.lab.pit import pit_dataset
from app.lab.selection import SelectionRule, completeness_report, score_strategy, select
from app.rules.schema import StrategyDefinition

DEFAULT_MULTIPLIERS = [0.5, 0.75, 1.0, 1.25, 1.5]


def _find(node: dict, cid: str):
    if node.get("kind") == "group":
        for k, ch in enumerate(node["children"]):
            if ch.get("id") == cid:
                return node, k
            hit = _find(ch, cid)
            if hit:
                return hit
    return None


def _leaves(node: dict):
    if node.get("kind") == "group":
        for ch in node["children"]:
            yield from _leaves(ch)
    else:
        yield node


def _variant(base: dict, cid: str, fn) -> dict:
    d = copy.deepcopy(base)
    hit = _find(d["root"], cid)
    if hit is None:
        raise ValueError(f"找不到條件 {cid}")
    parent, k = hit
    res = fn(parent["children"][k])
    if res is None:
        parent["children"].pop(k)
    else:
        parent["children"][k] = res
    return d


def generate_variants(base: dict, cfg: dict) -> list[dict]:
    """Variant specs: {key, name, kind, condition_id, value?, definition}."""
    out = []
    leaves = list(_leaves(base["root"]))
    label = {l["id"]: l.get("label") or l["id"] for l in leaves}
    pick = set(cfg.get("condition_ids") or [l["id"] for l in leaves])
    for leaf in leaves:
        cid = leaf["id"]
        if cid not in pick:
            continue
        name = label[cid]
        if cfg.get("remove_each", True) and len(leaves) > 1:
            out.append({"key": f"remove:{cid}", "name": f"移除「{name}」", "kind": "remove", "condition_id": cid,
                        "definition": _variant(base, cid, lambda n: None)})
        if cfg.get("type_swap", True):
            other = "soft" if leaf.get("type", "hard") == "hard" else "hard"
            out.append({"key": f"type:{cid}", "name": f"「{name}」改為{'軟性' if other == 'soft' else '硬性'}條件",
                        "kind": "type", "condition_id": cid,
                        "definition": _variant(base, cid, lambda n, o=other: {**n, "type": o})})
        if leaf.get("kind") == "compare" and leaf["right"].get("type") == "constant":
            v0 = float(leaf["right"]["value"])
            custom = (cfg.get("thresholds") or {}).get(cid)
            # a zero threshold has no natural scale (0 千元 vs 0 %): only user-given values are tested
            values = custom if custom else ([round(v0 * m, 6) for m in cfg.get("multipliers", DEFAULT_MULTIPLIERS)]
                                            if v0 != 0 else [])
            for v in values:
                out.append({"key": f"threshold:{cid}:{v}", "name": f"「{name}」門檻 = {v:g}", "kind": "threshold",
                            "condition_id": cid, "value": float(v), "base_value": v0,
                            "definition": _variant(base, cid, lambda n, v=v: {**n, "right": {**n["right"], "value": float(v)}})})
        if leaf.get("kind") == "trend" and cfg.get("trend_variants", True):
            n_per = int(leaf["periods"])
            for need in range(n_per, 0, -1):
                out.append({"key": f"trend:{cid}:{need}", "name": f"「{name}」{n_per} 次中至少 {need} 次",
                            "kind": "trend", "condition_id": cid, "value": need, "base_value": leaf.get("min_count") or n_per,
                            "definition": _variant(base, cid, lambda n, k=need: {**n, "min_count": k})})
            if leaf["direction"] in ("increasing", "non_decreasing"):
                def overall(n, per=n_per):
                    left = {**n["left"], "transform": "pct_change", "periods": per}
                    return {k: v for k, v in n.items() if k not in ("kind", "direction", "periods", "min_count", "basis", "left")} | {
                        "kind": "compare", "left": left, "operator": ">", "right": {"type": "constant", "value": 0}}
                out.append({"key": f"trend:{cid}:overall", "name": f"「{name}」改為 {n_per} 期整體成長（期末 > 期初）",
                            "kind": "trend", "condition_id": cid, "value": "overall",
                            "definition": _variant(base, cid, overall)})
    for k, c in enumerate(cfg.get("custom") or []):
        out.append({"key": f"custom:{k}", "name": c.get("name") or f"自訂設定 {k + 1}", "kind": "custom",
                    "condition_id": None, "definition": c["definition"]})
    return out


def run(full: Dataset, base_def: dict, cfg: dict, selection: SelectionRule, as_of: date | None, end: date | None,
        capital: float = 1_000_000, include_fees: bool = True, include_dividends: bool = True,
        industries=None, markets=None, progress=None, check=None) -> dict:
    ds = pit_dataset(full, as_of) if as_of else full
    with_returns = as_of is not None and end is not None and end > as_of
    specs = [{"key": "base", "name": "原始策略", "kind": "base", "condition_id": None, "definition": base_def}]
    specs += generate_variants(base_def, cfg)
    base_rows = None
    base_sel: set[str] = set()
    base_rank: dict[str, int] = {}
    results = []
    names: dict[str, str] = {}
    for k, spec in enumerate(specs):
        if check:
            check()
        if progress:
            progress(f"變體 {k + 1}/{len(specs)}：{spec['name']}", k, len(specs))
        try:
            d = StrategyDefinition.model_validate(spec["definition"])
        except Exception as e:  # an invalid variant (e.g. removing the last child of a group) is reported
            results.append({**{x: spec.get(x) for x in ("key", "name", "kind", "condition_id", "value", "base_value")},
                            "error": f"變體不合法：{e}"})
            continue
        rows = score_strategy(ds, d, industries, markets)
        chosen = select(rows, selection)
        sel = {r["code"] for r in chosen}
        names.update({r["code"]: r["name"] for r in rows})
        sel_rank = {r["code"]: k2 for k2, r in enumerate(sorted(chosen, key=lambda r: (-(r["score"] or -1), r["code"])), 1)}
        if base_rows is None:
            base_rows, base_sel, base_rank = rows, sel, sel_rank
        pass_rates = _pass_rates(rows)
        item = {**{x: spec.get(x) for x in ("key", "name", "kind", "condition_id", "value", "base_value")},
                "error": None, "selected_count": len(sel), "universe_size": len(rows),
                "completeness": {k2: v2 for k2, v2 in completeness_report(rows, selection).items() if k2 != "companies"},
                "added": sorted(sel - base_sel), "removed": sorted(base_sel - sel),
                "jaccard_vs_base": stats.jaccard(sel, base_sel),
                "rank_changes": [{"code": c, "base_rank": base_rank.get(c), "rank": sel_rank.get(c)}
                                 for c in sorted(sel | base_sel)][:300],
                "pass_rates": pass_rates, "definition": spec["definition"]}
        if with_returns:
            sim = portfolio.simulate({c: 1.0 for c in sel}, as_of, end, capital, include_fees, include_dividends)
            fu = followup(full, sorted(sel), ds.periods["annual"][-1], end)
            nxt = fu["years"][0] if fu["years"] else None
            item["returns"] = {k2: sim.get(k2) for k2 in ("total_return_pct", "annualized_pct", "max_drawdown_pct",
                                                          "volatility_pct", "sharpe", "invested_count")}
            item["followup_next"] = {"year": nxt, **({m: fu["summary"][nxt][m]["median"] for m in ("roa", "roe")} if nxt else {})}
        results.append(item)
    return {"variants": results, "names": names, "with_returns": with_returns,
            "completeness": completeness_report(base_rows or [], selection),
            "base_pass_rates": _pass_rates(base_rows or []),
            "dataset_as_of": as_of.isoformat() if as_of else None,
            "latest_annual": ds.periods["annual"][-1]}


def _pass_rates(rows: list[dict]) -> list[dict]:
    if not rows:
        return []
    ids = list(rows[0]["conditions"].keys())
    out = []
    for cid in ids:
        st = {"pass": 0, "fail": 0, "missing": 0}
        for r in rows:
            st[r["conditions"][cid]["status"]] += 1
        decided = st["pass"] + st["fail"]
        out.append({"id": cid, **st, "pass_rate": round(st["pass"] / decided, 4) if decided else None,
                    "missing_rate": round(st["missing"] / len(rows), 4)})
    return out
