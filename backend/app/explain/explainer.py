"""Explanation Engine — turns rule-engine results into traceable, human-readable explanations.

Every sentence is generated from computed values (never from an LLM) and carries a ``trace`` with
the rule id, the metric formula, the raw inputs, the periods and the data source, so each claim can
be audited. Missing data is reported as "待確認", never as poor performance.
"""

from __future__ import annotations

from app.data.sources import source_label
from app.indicators.dataset import Dataset
from app.indicators.registry import METRICS
from app.rules.engine import BENCHMARK_LABEL, DIRECTION_LABEL, OP_LABEL, fmt_value

STATUS_WORD = {"pass": "符合", "fail": "未符合", "missing": "資料不足"}


def _metric_trace(leaf: dict) -> dict:
    left = leaf["left"]
    return {
        "periods": left.get("periods"),
        "inputs": left.get("inputs"),
    }


def explain_leaf(leaf: dict, metric_key: str | None = None, data_source: str = "simulated") -> dict:
    left = leaf["left"]
    right = leaf.get("right")
    unit = left.get("unit")
    lv = fmt_value(left.get("value"), unit)
    status = leaf.get("raw_status") or leaf["status"]  # describe the comparison itself first

    if leaf["kind"] == "count":
        d = leaf.get("detail") or {}
        if status == "missing" and not leaf.get("missing_as_fail"):
            text = f"{left['description']}：{left.get('reason') or '資料不足'}。此項列為待確認／無法評估，不視為表現不佳。"
        elif leaf.get("missing_as_fail"):
            text = f"{left['description']}：{left.get('reason')}，依您的設定「資料不足即排除」，此項視為未通過。"
        else:
            mark = {"pass": "✓", "fail": "✗", "na": "不適用", "unknown": "資料不足"}
            parts = [f"{y['period']} {fmt_value(y.get('value'), unit) if y['status'] != 'na' else ''}{mark[y['status']]}"
                     for y in d.get("years", [])]
            scope = f"（適用條件：{d['applicable_rule']}；不適用 {d.get('not_applicable', 0)} 年不計分）" if d.get("applicable_rule") else ""
            text = (f"{left['description']} {'適用 ' if d.get('applicable_rule') else ''}{d.get('applicable')} 期中有 {d.get('hits')} 期符合「{leaf['operator']} "
                    f"{fmt_value(d.get('threshold'), unit)}」，要求：{d.get('requirement_text')}{scope}，{STATUS_WORD[status]}條件。"
                    + ("　明細：" + "；".join(parts) if parts else ""))
    elif leaf["kind"] == "trend":
        d = leaf.get("detail") or {}
        if status == "missing" and not leaf.get("missing_as_fail"):
            text = f"{left['description']}：資料不足（{left.get('reason') or '缺少部分期間'}），無法判斷是否{DIRECTION_LABEL[leaf['direction']]}。此項列為待確認，不視為表現不佳。"
        elif leaf.get("missing_as_fail"):
            text = f"{left['description']}：資料不足（{left.get('reason')}），依您的設定「資料不足即排除」，此項視為未通過。"
        else:
            parts = []
            for ch in d.get("changes", []):
                parts.append(f"{ch['from']}→{ch['to']} {fmt_value(ch['start'], unit)}→{fmt_value(ch['end'], unit)}{'' if ch['ok'] else '✗'}")
            text = (f"{left['description']} 最近 {d.get('periods')} 次變化中有 {d.get('hits')} 次"
                    f"{DIRECTION_LABEL[leaf['direction']]}（要求至少 {d.get('required')} 次），{STATUS_WORD[status]}條件。"
                    + ("　明細：" + "；".join(parts) if parts else ""))
    else:
        op = leaf["operator"]
        if right is None:
            rhs = ""
        elif op == "between":
            rhs = f"介於 {fmt_value(right.get('value'), unit)} 與 {fmt_value(leaf.get('upper'), unit)} 之間"
        else:
            rv = fmt_value(right.get("value"), unit)
            if right["description"] == "使用者設定門檻":
                rhs = f"{OP_LABEL[op]} {rv}"
            else:
                rhs = f"{OP_LABEL[op]} {right['description']}（{rv}）"
        if status == "missing":
            why = left.get("reason") if left.get("value") is None else (right or {}).get("reason")
            what = left["description"] if left.get("value") is None else (right or {}).get("description", "比較基準")
            if leaf.get("missing_as_fail"):
                text = f"{what}：資料不足（{why}），依您的設定「資料不足即排除」，此項視為未通過。"
            else:
                text = f"{what}：資料不足（{why}）。此項列為待確認，不視為表現不佳。"
        else:
            text = f"{left['description']} 為 {lv}，{'符合' if status == 'pass' else '未符合'}「{rhs}」的要求。"
            if status == "fail" and leaf["type"] == "soft" and leaf.get("satisfaction") is not None:
                text += f"（軟性條件，部分得分 {leaf['satisfaction'] * 100:.0f}%）"

    if leaf.get("negated") and leaf["status"] != "missing" and not leaf.get("missing_as_fail"):
        text += ("（此條件位於 NOT 群組，策略要求它「不成立」："
                 + ("未成立，因此符合策略。）" if leaf["status"] == "pass" else "成立，因此不符合策略。）"))

    m = METRICS.get(metric_key) if metric_key else None
    return {
        "condition_id": leaf["id"],
        "label": leaf["label"],
        "type": leaf["type"],
        "status": leaf["status"],
        "text": text,
        "trace": {
            "rule_id": leaf["id"],
            "metric": metric_key,
            "metric_name": m.name if m else None,
            "formula": m.formula if m else None,
            "left": left,
            "right": right,
            "data_source": source_label(data_source),
        },
    }


def explain_result(result: dict, definition, ds: Dataset) -> dict:
    """Full explanation for one company result produced by screening.evaluate_company."""
    from app.rules.schema import FormulaOperand, MetricOperand, iter_conditions

    metric_of = {}
    for cond, _ in iter_conditions(definition.root):
        if isinstance(cond.left, MetricOperand):
            metric_of[cond.id] = cond.left.metric
        elif isinstance(cond.left, FormulaOperand):
            metric_of[cond.id] = None
    source = ds.companies[result["code"]].data_source
    items = [explain_leaf(l, metric_of.get(l["id"]), source) for l in result["conditions"]]

    hard_fail = [i for i in items if i["type"] == "hard" and i["status"] == "fail"]
    hard_missing = [i for i in items if i["type"] == "hard" and i["status"] == "missing"]
    soft_fail = [i for i in items if i["type"] == "soft" and i["status"] == "fail"]
    soft_missing = [i for i in items if i["type"] == "soft" and i["status"] == "missing"]

    n = result["total"]
    head = (f"{result['name']}（{result['code']}）在目前策略的 {n} 項條件中，符合 {result['passed']} 項、"
            f"未達標 {result['failed']} 項、資料不足 {result['missing']} 項。")
    cls = result["classification"]
    if cls == "full":
        verdict = "所有硬性條件與軟性條件皆達標，列為「完全符合」。"
    elif cls == "partial":
        verdict = "硬性條件皆通過，列為「部分符合」"
        bits = []
        if soft_fail:
            bits.append("未達標的軟性條件：" + "、".join(i["label"] for i in soft_fail))
        if soft_missing:
            bits.append("資料不足的軟性條件：" + "、".join(i["label"] for i in soft_missing))
        verdict += ("；" + "；".join(bits) if bits else "") + "。"
    elif cls == "insufficient":
        verdict = ("沒有硬性條件被判定為不通過，但下列硬性條件因資料不足無法判斷，列為「資料不足待確認」："
                   + "、".join(i["label"] for i in hard_missing) + "。")
    else:
        verdict = "未入選原因：硬性條件 " + "、".join(f"「{i['label']}」" for i in hard_fail) + " 未通過。"
        if not hard_fail:
            verdict = "未入選原因：硬性條件群組的邏輯組合（AND/OR/NOT）未成立。"

    score_note = None
    if result["score"] is not None:
        if result["score_basis"] == "soft_weighted":
            score_note = (f"個人化評分 {result['score']:.1f} 分＝軟性條件加權滿足度（有資料的權重覆蓋 "
                          f"{result['score_coverage'] * 100:.0f}%）。")
        else:
            score_note = f"個人化評分 {result['score']:.1f} 分＝通過的硬性條件比例（策略未設定軟性條件）。"
        if result["low_confidence"]:
            score_note += " 由於多數評分條件資料不足，此分數可信度較低。"

    return {
        "summary": head + verdict,
        "score_note": score_note,
        "items": items,
        "disclaimer": "本分析依您設定的條件由程式計算，僅供研究參考，不構成任何投資建議。"
                      + ("資料為模擬資料，非真實企業財務數據。" if ds.is_simulated else ""),
    }


__all__ = ["explain_result", "explain_leaf", "BENCHMARK_LABEL"]
