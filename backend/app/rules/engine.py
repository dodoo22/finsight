"""Financial Rule Engine — executes a validated StrategyDefinition against the dataset.

Semantics (public, also documented in docs/SCORING.md)
-----------------------------------------------------
Leaf status: ``pass`` | ``fail`` | ``missing``.  ``missing`` means the data needed to decide is not
available; it is never treated as poor performance (unless the user explicitly set
``missing_policy="exclude"`` on that condition).

Group logic (hard conditions only, three-valued / Kleene):
    AND: any fail → fail; else any missing → missing; else pass
    OR : any pass → pass; else any missing → missing; else fail
    NOT (negate): pass ↔ fail, missing stays missing
Soft conditions are ignored by the logic; a group with no hard descendants is neutral.

Benchmarks (industry / market statistics) are computed over *all* companies in the dataset with a
valid value for the same operand, not only the strategy's universe. Industry statistics need ≥ 3
valid peers; otherwise the benchmark is missing.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field

import numpy as np

from app.indicators.dataset import Dataset, MetricPoint
from app.indicators.registry import METRICS, UNIT_LABEL, MissingValue
from app.rules.formula import compile_formula, evaluate_formula
from app.rules.schema import (
    BenchmarkOperand,
    CompareCondition,
    Condition,
    ConstantOperand,
    CountCondition,
    FormulaOperand,
    Group,
    MetricOperand,
    StrategyDefinition,
    TrendCondition,
    iter_conditions,
)

MIN_INDUSTRY_PEERS = 3
TRANSFORM_LABEL = {
    "value": "", "mean": "平均", "median": "中位數", "min": "最小值", "max": "最大值",
    "stdev": "標準差", "cagr": "CAGR", "change": "變化量", "pct_change": "變化率",
}
BENCHMARK_LABEL = {
    "industry_mean": "同產業平均", "industry_median": "同產業中位數", "industry_percentile": "同產業第 {p} 百分位",
    "market_mean": "全市場平均", "market_median": "全市場中位數", "market_percentile": "全市場第 {p} 百分位",
    "self_history_mean": "自身過去 {n} 期平均", "self_history_median": "自身過去 {n} 期中位數",
    "self_history_min": "自身過去 {n} 期最小值", "self_history_max": "自身過去 {n} 期最大值",
}
OP_LABEL = {">": "大於", ">=": "大於或等於", "<": "小於", "<=": "小於或等於", "==": "等於", "!=": "不等於",
            "between": "介於"}
DIRECTION_LABEL = {"increasing": "持續成長", "decreasing": "持續下降", "non_decreasing": "未下降",
                   "non_increasing": "未上升"}


@dataclass
class OperandValue:
    value: float | None
    description: str
    unit: str | None = None
    periods: list[str] = field(default_factory=list)
    inputs: dict = field(default_factory=dict)
    reason: str | None = None
    reason_code: str | None = None
    benchmark: dict | None = None

    def public(self) -> dict:
        d = asdict(self)
        if self.value is not None:
            d["value"] = round(self.value, 4)
        return d


@dataclass
class LeafResult:
    id: str
    label: str
    kind: str
    type: str
    weight: float
    status: str  # pass | fail | missing
    left: OperandValue
    right: OperandValue | None = None
    operator: str | None = None
    upper: float | None = None
    direction: str | None = None
    satisfaction: float | None = None
    missing_as_fail: bool = False
    negated: bool = False
    raw_status: str | None = None  # the comparison's own result before NOT-group inversion
    detail: dict = field(default_factory=dict)

    def public(self) -> dict:
        return {
            "id": self.id, "label": self.label, "kind": self.kind, "type": self.type, "weight": self.weight,
            "status": self.status, "raw_status": self.raw_status or self.status, "negated": self.negated,
            "operator": self.operator, "upper": self.upper, "direction": self.direction,
            "satisfaction": None if self.satisfaction is None else round(self.satisfaction, 4),
            "missing_as_fail": self.missing_as_fail,
            "left": self.left.public(), "right": self.right.public() if self.right else None,
            "detail": self.detail,
        }


def _key(obj) -> str:
    return json.dumps(obj.model_dump(), sort_keys=True, ensure_ascii=False)


def _fmt(v: float | None, unit: str | None) -> str:
    if v is None:
        return "—"
    if unit == "percent":
        return f"{v:,.2f}%"
    if unit == "times":
        return f"{v:,.2f} 倍"
    if unit == "twd_k":
        return f"{v:,.0f} 千元"
    if unit == "twd":
        return f"{v:,.2f} 元"
    if unit == "shares_k":
        return f"{v:,.0f} 千股"
    if unit == "days":
        return f"{v:,.1f} 天"
    return f"{v:,.4g}"


def operand_name(op: MetricOperand | FormulaOperand) -> str:
    if isinstance(op, MetricOperand):
        m = METRICS.get(op.metric)
        return m.name if m else op.metric
    return op.label or op.expression


def operand_unit(op) -> str | None:
    if isinstance(op, MetricOperand):
        m = METRICS.get(op.metric)
        base = m.unit if m else None
    elif isinstance(op, FormulaOperand):
        base = None if op.unit == "none" else op.unit
    else:
        return None
    if op.transform in ("cagr", "pct_change"):
        return "percent"
    return base


class RuleEngine:
    def __init__(self, dataset: Dataset, definition: StrategyDefinition):
        self.ds = dataset
        self.d = definition
        self._operand_cache: dict[tuple[str, str], OperandValue] = {}
        self._bench_cache: dict[tuple[str, str], tuple[float | None, dict]] = {}
        self._leaf_cache: dict[tuple[str, str], LeafResult] = {}
        self._formula_cache: dict[tuple[str, str], object] = {}
        self.conditions: list[Condition] = [c for c, _ in iter_conditions(definition.root)]
        # parity of NOT groups above each leaf: a leaf under an odd number of negated groups is
        # "satisfied" (for the strategy) when its own comparison is NOT true.
        self.negated: dict[str, bool] = {}

        def _mark(node, parity: bool):
            if isinstance(node, Group):
                for ch in node.children:
                    _mark(ch, parity ^ node.negate)
            else:
                self.negated[node.id] = parity

        _mark(definition.root, False)

    # ---------------------------------------------------------------- universe
    def universe(self) -> list[str]:
        u = self.d.universe
        out = []
        for code, c in self.ds.companies.items():
            if u.industries and c.industry not in u.industries:
                continue
            if u.markets and c.market not in u.markets:
                continue
            if code in u.exclude_codes:
                continue
            out.append(code)
        return sorted(out)

    # ---------------------------------------------------------------- series access
    def _series_point(self, op: MetricOperand | FormulaOperand, code: str, idx: int) -> MetricPoint:
        if isinstance(op, MetricOperand):
            return self.ds.point(code, op.metric, op.frequency, idx)
        fk = (op.expression, op.frequency)
        f = self._formula_cache.get(fk)
        if f is None:
            f = compile_formula(op.expression, op.frequency)
            self._formula_cache[fk] = f
        try:
            v, inputs = evaluate_formula(f, lambda m, i: self.ds.point(code, m, op.frequency, i), idx)
            return MetricPoint(v, None, None, inputs)
        except MissingValue as e:
            return MetricPoint(None, e.reason, e.code)

    def eval_operand(self, op: MetricOperand | FormulaOperand, code: str, extra_offset: int = 0) -> OperandValue:
        ck = (_key(op) + f"|{extra_offset}", code)
        if ck in self._operand_cache:
            return self._operand_cache[ck]
        freq = op.frequency
        base = self.ds.latest_index(freq) - op.offset - extra_offset
        name = operand_name(op)
        unit = operand_unit(op)
        tr = op.transform
        n = op.periods or 1

        def lbl(i):
            return self.ds.label_at(freq, i) or "?"

        if tr == "value":
            p = self._series_point(op, code, base)
            ov = OperandValue(p.value, f"{name}（{lbl(base)}）", unit, [lbl(base)], p.inputs, p.reason, p.code)
        elif tr in ("mean", "median", "min", "max", "stdev"):
            idxs = list(range(base - n + 1, base + 1))
            pts = [self._series_point(op, code, i) for i in idxs]
            labels = [lbl(i) for i in idxs]
            desc = f"{name} {labels[0]}–{labels[-1]} {n} 期{TRANSFORM_LABEL[tr]}"
            missing = [(labels[k], p) for k, p in enumerate(pts) if p.value is None]
            values = {labels[k]: p.value for k, p in enumerate(pts)}
            if missing:
                why = "；".join(f"{l}：{p.reason}" for l, p in missing[:3])
                ov = OperandValue(None, desc, unit, labels, {"series": values}, f"區間內資料不足（{why}）",
                                  missing[0][1].code or "missing_input")
            else:
                arr = np.array([p.value for p in pts], dtype=float)
                v = {"mean": arr.mean, "median": lambda: float(np.median(arr)), "min": arr.min, "max": arr.max,
                     "stdev": lambda: float(arr.std(ddof=1))}[tr]()
                ov = OperandValue(float(v), desc, unit, labels, {"series": values})
        else:  # cagr / change / pct_change — compare endpoint vs. n periods earlier
            p0 = self._series_point(op, code, base - n)
            p1 = self._series_point(op, code, base)
            l0, l1 = lbl(base - n), lbl(base)
            years = n / 4 if freq == "quarterly" else n
            label_extra = f"{years:g} 年" if tr == "cagr" else f"{n} 期"
            desc = f"{name} {label_extra}{TRANSFORM_LABEL[tr]}（{l0}→{l1}）"
            inputs = {"start": p0.value, "end": p1.value, "start_period": l0, "end_period": l1}
            if p0.value is None or p1.value is None:
                bad = p0 if p0.value is None else p1
                ov = OperandValue(None, desc, unit, [l0, l1], inputs, bad.reason or "資料不足", bad.code)
            elif tr == "change":
                ov = OperandValue(p1.value - p0.value, desc, unit, [l0, l1], inputs)
            elif p0.value <= 0 or (tr == "cagr" and p1.value <= 0):
                ov = OperandValue(None, desc, unit, [l0, l1], inputs,
                                  "起始值或結束值 ≤ 0，CAGR／變化率不具意義", "invalid_denominator")
            elif tr == "pct_change":
                ov = OperandValue((p1.value / p0.value - 1) * 100, desc, unit, [l0, l1], inputs)
            else:
                ov = OperandValue(((p1.value / p0.value) ** (1 / years) - 1) * 100, desc, unit, [l0, l1], inputs)
        self._operand_cache[ck] = ov
        return ov

    # ---------------------------------------------------------------- benchmarks
    def eval_benchmark(self, b: BenchmarkOperand, left: MetricOperand | FormulaOperand, code: str) -> OperandValue:
        unit = operand_unit(left)
        p = b.percentile
        n = b.periods or 0
        label = BENCHMARK_LABEL[b.benchmark].format(p=f"{p:g}" if p is not None else "?", n=n)
        if b.multiplier != 1:
            label += f" × {b.multiplier:g}"
        company = self.ds.companies[code]

        if b.benchmark.startswith("self_history"):
            vals = []
            used = []
            for k in range(1, n + 1):
                ov = self.eval_operand(left, code, extra_offset=k)
                if ov.value is not None:
                    vals.append(ov.value)
                    used.append(ov.periods[-1] if ov.periods else str(k))
            need = max(1, math.ceil(n * 0.6))
            info = {"kind": b.benchmark, "sample_size": len(vals), "required": need, "periods": used}
            if len(vals) < need:
                return OperandValue(None, label, unit, used, {}, f"自身歷史有效資料僅 {len(vals)} 期，少於所需 {need} 期",
                                    "insufficient_history", info)
            arr = np.array(vals)
            agg = {"self_history_mean": arr.mean(), "self_history_median": np.median(arr),
                   "self_history_min": arr.min(), "self_history_max": arr.max()}[b.benchmark]
            v = float(agg) * b.multiplier
            info["raw_value"] = float(agg)
            return OperandValue(v, label, unit, used, {"history": dict(zip(used, vals))}, None, None, info)

        industry = company.industry if b.benchmark.startswith("industry") else None
        ck = (_key(left) + "|" + _key(b), industry or "__market__")
        if ck not in self._bench_cache:
            peers = self.ds.peers(industry)
            vals = {}
            for pc in peers:
                ov = self.eval_operand(left, pc)
                if ov.value is not None:
                    vals[pc] = ov.value
            info = {"kind": b.benchmark, "scope": industry or "全市場", "sample_size": len(vals),
                    "peer_count": len(peers)}
            if len(vals) < (MIN_INDUSTRY_PEERS if industry else 5):
                self._bench_cache[ck] = (None, info)
            else:
                arr = np.array(list(vals.values()))
                if b.benchmark.endswith("mean"):
                    raw = float(arr.mean())
                elif b.benchmark.endswith("median"):
                    raw = float(np.median(arr))
                else:
                    raw = float(np.percentile(arr, p or 50))
                info["raw_value"] = raw
                self._bench_cache[ck] = (raw * b.multiplier, info)
        v, info = self._bench_cache[ck]
        scope = info["scope"]
        desc = f"{label}（{scope}，有效樣本 {info['sample_size']} 家）"
        if v is None:
            return OperandValue(None, desc, unit, [], {}, f"{scope}有效樣本僅 {info['sample_size']} 家，不足以計算基準",
                                "insufficient_peers", info)
        return OperandValue(v, desc, unit, [], {}, None, None, info)

    def eval_right(self, cond: CompareCondition, code: str) -> OperandValue:
        r = cond.right
        unit = operand_unit(cond.left)
        if isinstance(r, ConstantOperand):
            return OperandValue(r.value, "使用者設定門檻", unit)
        if isinstance(r, BenchmarkOperand):
            return self.eval_benchmark(r, cond.left, code)
        return self.eval_operand(r, code)

    # ---------------------------------------------------------------- leaves
    def evaluate_leaf(self, cond: Condition, code: str) -> LeafResult:
        ck = (cond.id, code)
        if ck in self._leaf_cache:
            return self._leaf_cache[ck]
        if isinstance(cond, CompareCondition):
            res = self._compare(cond, code)
        elif isinstance(cond, CountCondition):
            res = self._count(cond, code)
        else:
            res = self._trend(cond, code)
        res.raw_status = res.status
        if self.negated.get(cond.id) and res.status != "missing":
            # Effective status for the strategy: the condition sits under NOT.
            res.negated = True
            res.status = "pass" if res.status == "fail" else "fail"
            if res.satisfaction is not None:
                res.satisfaction = 1.0 if res.status == "pass" else (
                    0.0 if self.d.scoring.soft_mode == "binary" else max(0.0, 1.0 - res.satisfaction))
        elif self.negated.get(cond.id):
            res.negated = True
        if res.status == "missing" and cond.missing_policy == "exclude":
            res.status = "fail"
            res.missing_as_fail = True
            res.satisfaction = 0.0 if cond.type == "soft" else res.satisfaction
        self._leaf_cache[ck] = res
        return res

    def default_label(self, cond: Condition) -> str:
        if cond.label:
            return cond.label
        left = cond.left
        name = operand_name(left)
        if isinstance(left, (MetricOperand, FormulaOperand)) and left.transform != "value":
            name += f" {left.periods} 期{TRANSFORM_LABEL[left.transform]}"
        if isinstance(cond, TrendCondition):
            return f"{name} 最近 {cond.periods} 次{DIRECTION_LABEL[cond.direction]}"
        if isinstance(cond, CountCondition):
            return f"{name} {cond.operator} {_fmt(cond.value, operand_unit(left))}：{count_requirement_text(cond)}"
        r = cond.right
        unit = operand_unit(left)
        if isinstance(r, ConstantOperand):
            if cond.operator == "between":
                rhs = f"{_fmt(r.value, unit)} ~ {_fmt(cond.upper, unit)}"
            else:
                rhs = _fmt(r.value, unit)
        elif isinstance(r, BenchmarkOperand):
            rhs = BENCHMARK_LABEL[r.benchmark].format(p=f"{r.percentile:g}" if r.percentile is not None else "?",
                                                      n=r.periods or 0)
            if r.multiplier != 1:
                rhs += f" × {r.multiplier:g}"
        else:
            rhs = operand_name(r)
        return f"{name} {cond.operator} {rhs}"

    def _compare(self, cond: CompareCondition, code: str) -> LeafResult:
        left = self.eval_operand(cond.left, code)
        right = self.eval_right(cond, code)
        res = LeafResult(cond.id, self.default_label(cond), "compare", cond.type, cond.weight, "missing", left, right,
                         cond.operator, cond.upper)
        if left.value is None or right.value is None:
            res.satisfaction = None
            return res
        ok = compare_values(left.value, cond.operator, right.value, cond.upper)
        res.status = "pass" if ok else "fail"
        res.satisfaction = self._soft_satisfaction(cond, left.value, right.value, ok)
        return res

    def _soft_satisfaction(self, cond: CompareCondition, lv: float, rv: float, ok: bool) -> float:
        if ok:
            return 1.0
        if self.d.scoring.soft_mode == "binary" or cond.operator in ("==", "!="):
            return 0.0
        if cond.operator == "between":
            gap = (rv - lv) if lv < rv else (lv - (cond.upper or rv))
            ref = max(abs(rv), abs(cond.upper or rv))
        else:
            gap = abs(lv - rv)
            ref = abs(rv)
        unit = operand_unit(cond.left)
        floor = {"percent": 1.0, "times": 0.1}.get(unit or "", 1e-9)
        tol = cond.tolerance or max(ref * self.d.scoring.default_tolerance_ratio, floor)
        return max(0.0, 1.0 - gap / tol)

    def _trend(self, cond: TrendCondition, code: str) -> LeafResult:
        op = cond.left
        freq = op.frequency
        lag = 4 if (freq == "quarterly" and cond.basis == "yoy") else 1
        base = self.ds.latest_index(freq) - op.offset
        need_idx = [base - k * lag for k in range(cond.periods, -1, -1)]  # oldest .. latest
        pts = [self._series_point(op, code, i) for i in need_idx]
        labels = [self.ds.label_at(freq, i) or "?" for i in need_idx]
        unit = operand_unit(op)
        name = operand_name(op)
        desc = f"{name} {labels[0]}–{labels[-1]}"
        series = {labels[k]: pts[k].value for k in range(len(pts))}
        left = OperandValue(pts[-1].value, desc, unit, labels, {"series": series})
        res = LeafResult(cond.id, self.default_label(cond), "trend", cond.type, cond.weight, "missing", left,
                         direction=cond.direction)
        missing = [(labels[k], p) for k, p in enumerate(pts) if p.value is None]
        if missing:
            left.reason = "；".join(f"{l}：{p.reason}" for l, p in missing[:3])
            left.reason_code = missing[0][1].code
            return res
        changes = []
        hits = 0
        for k in range(1, len(pts)):
            a, b = pts[k - 1].value, pts[k].value
            ok = {"increasing": b > a, "decreasing": b < a, "non_decreasing": b >= a, "non_increasing": b <= a}[cond.direction]
            hits += ok
            changes.append({"from": labels[k - 1], "to": labels[k], "start": a, "end": b, "ok": bool(ok)})
        required = cond.min_count or cond.periods
        res.status = "pass" if hits >= required else "fail"
        res.detail = {"changes": changes, "hits": hits, "required": required, "periods": cond.periods}
        if res.status == "pass":
            res.satisfaction = 1.0
        else:
            res.satisfaction = 0.0 if self.d.scoring.soft_mode == "binary" else hits / cond.periods
        return res

    def _count(self, cond: CountCondition, code: str) -> LeafResult:
        op = cond.left
        freq = op.frequency
        base = self.ds.latest_index(freq) - op.offset
        idxs = list(range(base - cond.periods + 1, base + 1))  # oldest .. latest; lag() only looks backwards
        labels = [self.ds.label_at(freq, i) or "?" for i in idxs]
        unit = operand_unit(op)
        app = cond.applicable_when
        years = []
        for i, lbl in zip(idxs, labels):
            y = {"period": lbl, "value": None, "applicable_value": None, "status": None, "reason": None}
            if app is not None:
                ap = self._series_point(app.left, code, i)
                y["applicable_value"] = ap.value
                if ap.value is None:
                    y["applicable"] = None
                else:
                    y["applicable"] = compare_values(ap.value, app.operator, app.value)
                    if not y["applicable"]:
                        y["status"] = "na"
                        years.append(y)
                        continue
            p = self._series_point(op, code, i)
            y["value"] = p.value
            if p.value is None or (app is not None and y["applicable"] is None):
                y["status"] = "unknown"
                y["reason"] = p.reason if p.value is None else "適用條件所需資料不足"
                y["applicable_unknown"] = app is not None and y["applicable"] is None
            else:
                y["status"] = "pass" if compare_values(p.value, cond.operator, cond.value) else "fail"
            years.append(y)

        hits = sum(y["status"] == "pass" for y in years)
        fails = sum(y["status"] == "fail" for y in years)
        na = sum(y["status"] == "na" for y in years)
        unk_app = [y for y in years if y["status"] == "unknown" and y.get("applicable_unknown")]
        unk_test = [y for y in years if y["status"] == "unknown" and not y.get("applicable_unknown")]
        # three-valued: try every way the unknown periods could turn out; decided only if all agree
        outcomes = set()
        for a in range(len(unk_test) + 1):  # a of the test-unknown periods pass
            for b in range(len(unk_app) + 1):  # b of the applicability-unknown periods pass ...
                for c in range(len(unk_app) - b + 1):  # ... c fail, the rest not applicable
                    outcomes.add(count_outcome(cond, hits + a + b, fails + len(unk_test) - a + c))
        n_app = hits + fails
        required = count_required(cond, n_app)
        desc = f"{operand_name(op)} {labels[0]}–{labels[-1]}"
        left = OperandValue(None, desc, unit, labels, {"series": {y["period"]: y["value"] for y in years}})
        res = LeafResult(cond.id, self.default_label(cond), "count", cond.type, cond.weight, "missing", left,
                         operator=cond.operator)
        res.detail = {"years": years, "hits": hits, "applicable": n_app, "not_applicable": na,
                      "unknown": len(unk_app) + len(unk_test), "required": required, "periods": cond.periods,
                      "requirement": cond.requirement, "requirement_text": count_requirement_text(cond),
                      "threshold": cond.value, "applicable_rule": count_applicability_text(cond)}
        if outcomes == {"pass"} or outcomes == {"fail"}:
            res.status = outcomes.pop()
            left.value = float(hits)
            res.satisfaction = 1.0 if res.status == "pass" else (
                0.0 if self.d.scoring.soft_mode == "binary" else (hits / n_app if n_app else 0.0))
            return res
        if outcomes == {"na"}:
            left.reason = (f"{labels[0]}–{labels[-1]} 沒有適用年度（{count_applicability_text(cond)}不成立），無法評估"
                           if na == len(years) else
                           f"{labels[0]}–{labels[-1]} 適用年度少於 {cond.min_applicable} 年，無法評估")
            left.reason_code = "not_applicable"
            return res
        bad = [y for y in years if y["status"] == "unknown"]
        left.reason = "；".join(f"{y['period']}：{y['reason'] or '資料不足'}" for y in bad[:3]) or "資料不足"
        left.reason_code = "missing_input"
        return res

    # ---------------------------------------------------------------- tree logic
    def combine(self, node, code: str, overrides: dict[str, str | None] | None = None) -> str | None:
        """Hard-logic status for a node: pass | fail | missing | None (neutral)."""
        if not isinstance(node, Group):
            if node.type != "hard":
                return None
            if overrides and node.id in overrides:
                ov = overrides[node.id]  # overrides are expressed as effective status
            else:
                ov = self.evaluate_leaf(node, code).status
            if ov is None or ov == "missing" or not self.negated.get(node.id):
                return ov
            # convert effective status back to raw so the NOT groups on the way up re-invert it
            return "pass" if ov == "fail" else "fail"
        statuses = [s for s in (self.combine(ch, code, overrides) for ch in node.children) if s is not None]
        if not statuses:
            return None
        if node.logic == "AND":
            out = "fail" if "fail" in statuses else ("missing" if "missing" in statuses else "pass")
        else:
            out = "pass" if "pass" in statuses else ("missing" if "missing" in statuses else "fail")
        if node.negate and out != "missing":
            out = "pass" if out == "fail" else "fail"
        return out

    def hard_status(self, code: str, overrides: dict[str, str | None] | None = None) -> str:
        s = self.combine(self.d.root, code, overrides)
        return "pass" if s is None else s


def compare_values(lv: float, op: str, rv: float, upper: float | None = None) -> bool:
    eps = 1e-9
    if op == ">":
        return lv > rv
    if op == ">=":
        return lv >= rv - eps
    if op == "<":
        return lv < rv
    if op == "<=":
        return lv <= rv + eps
    if op == "==":
        return abs(lv - rv) <= eps
    if op == "!=":
        return abs(lv - rv) > eps
    if op == "between":
        return rv - eps <= lv <= (upper if upper is not None else rv) + eps
    raise ValueError(op)


def count_required(cond: CountCondition, n_applicable: int) -> int:
    if cond.requirement == "all":
        return n_applicable
    if cond.requirement == "majority":
        return n_applicable // 2 + 1
    return cond.min_count or cond.periods


def count_outcome(cond: CountCondition, hits: int, fails: int) -> str:
    n = hits + fails
    if n < cond.min_applicable:
        return "na"
    return "pass" if hits >= count_required(cond, n) else "fail"


def count_requirement_text(cond: CountCondition) -> str:
    scope = "適用年度" if cond.applicable_when is not None else "各期"
    if cond.requirement == "all":
        return f"最近 {cond.periods} 期{scope}全部符合"
    if cond.requirement == "majority":
        return f"最近 {cond.periods} 期{scope}過半數符合"
    return f"最近 {cond.periods} 期至少 {cond.min_count or cond.periods} 期符合"


def count_applicability_text(cond: CountCondition) -> str | None:
    a = cond.applicable_when
    if a is None:
        return None
    return a.label or f"{operand_name(a.left)} {a.operator} {a.value:g}"


def fmt_value(v: float | None, unit: str | None) -> str:
    return _fmt(v, unit)


__all__ = ["RuleEngine", "LeafResult", "OperandValue", "compare_values", "count_outcome", "count_required", "fmt_value",
           "UNIT_LABEL"]
