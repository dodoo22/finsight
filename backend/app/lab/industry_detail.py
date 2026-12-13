"""Company-level views of a finished industry study, read only from what the experiment stored.

Nothing here selects, scores or re-computes indicators: values, evaluability, eligibility, the selected codes,
the codes left out of the backtest and returns all come from the stored panel (`result["panel"]`) and the stored
per-period results. Company names are looked up from the current company table (identity only, not financial data).
"""

from __future__ import annotations

from collections import defaultdict

# panel columns this view needs; experiments missing any of them say so instead of filling in from current data
REQUIRED = ["period_start", "code", "research_industry", "item_key", "value", "evaluable", "selected"]
OPTIONAL = ["eligible", "exclusion_reason", "classification", "industry_pct_rank", "quintile", "selection_rule",
            "in_common_roe_next", "in_common_roa_next", "in_common_return", "roe_next", "roa_next", "return_pct",
            "return_missing_reason", "return_flags", "item_kind", "direction", "item_name"]

STATUS_LABEL = {"selected": "入選", "not_selected": "未入選", "unevaluable": "無法評估", "stats_only": "僅統計分析",
                "not_applicable": "不適用於該產業"}

DETAIL_COLUMNS = [
    ("code", "股票代號"), ("name", "公司名稱（目前資料）"), ("item_key", "策略／指標代碼"), ("item_name", "策略／指標"),
    ("value", "策略分數或指標原始值（選股日 PIT）"), ("rank", "產業內排名（依該項目方向）"), ("rank_of", "可排名家數"),
    ("industry_pct_rank", "產業內百分位（原始值，0＝最低）"), ("status", "狀態"), ("selected", "是否入選"),
    ("in_backtest", "是否實際納入回測"), ("in_portfolio_pool", "是否在投資組合選股母體"),
    ("in_common_return", "是否在後續報酬共同有效樣本"), ("return_pct", "後續投資報酬率（%）"),
    ("reason", "缺失值、未入選或未納入回測原因"), ("return_flags", "股價異常及企業行動警示"),
]


class DetailError(ValueError):
    pass


def _rows(result: dict) -> tuple[list[dict], list[str]]:
    pnl = (result or {}).get("panel")
    if not pnl or not pnl.get("columns"):
        return [], ["panel（逐家資料）"]
    cols = pnl["columns"]
    missing = [c for c in REQUIRED if c not in cols]
    return [dict(zip(cols, r)) for r in pnl["rows"]], missing


def _period(result: dict, start: str) -> dict:
    for per in result.get("periods") or []:
        if per.get("start") == start:
            return per
    raise DetailError(f"實驗中沒有起日為 {start} 的研究期間")


def _rank(rows: list[dict], kind: str | None, direction: str | None) -> dict[str, int | None]:
    """Competition rank (1, 2, 2, 4) among evaluable companies, in the item's own order. No order → no rank."""
    if kind in ("rules", "piotroski"):
        desc = True
    elif direction in ("desc", "asc"):
        desc = direction == "desc"
    else:
        return {}
    vals = sorted([r["value"] for r in rows if r.get("evaluable") and r.get("value") is not None], reverse=desc)
    first: dict[float, int] = {}
    for i, v in enumerate(vals):
        first.setdefault(v, i + 1)
    return {r["code"]: first.get(r["value"]) for r in rows if r.get("evaluable") and r.get("value") is not None}


def _item_meta(result: dict, key: str) -> dict:
    return (result.get("items") or {}).get(key) or {}


def _cell(r: dict, item_out: dict, pool: set[str] | None, excluded: dict[str, str], rule: str | None) -> dict:
    """Status of one company for one item, from the stored row and the stored portfolio of that item."""
    pf = item_out.get("portfolio") or {}
    selects = r.get("selected") is not None
    if not r.get("evaluable"):
        status = "unevaluable"
    elif not selects:
        status = "stats_only"
    else:
        status = "selected" if r["selected"] else "not_selected"
    in_pool = None
    if selects and r.get("evaluable"):
        in_pool = bool(r.get("eligible", True)) and (pool is None or r["code"] in pool)
    in_bt = None
    if status == "selected":
        in_bt = r["code"] not in excluded
    reason = None
    if status == "unevaluable":
        reason = r.get("exclusion_reason") or "無法評估（實驗未記錄原因）"
    elif status == "stats_only":
        reason = pf.get("reason") or "此項目不選股，只做統計分析"
    elif status == "not_selected":
        if r.get("eligible") is False:
            reason = "未進入選股母體（規則策略未通過硬性條件）" if r.get("item_kind") == "rules" else "未進入選股母體"
        elif pool is not None and r["code"] not in pool:
            reason = "不在投資組合共同可評估母體（有其他選股項目無法評估此企業）"
        else:
            reason = f"未達本次選股規則：{rule}" if rule else "未達本次選股規則"
    elif status == "selected" and not in_bt:
        reason = f"入選但未納入回測：{excluded[r['code']]}"
    return {"status": status, "status_label": STATUS_LABEL[status], "selected": r.get("selected"),
            "in_backtest": in_bt, "in_portfolio_pool": in_pool, "reason": reason}


def _context(result: dict, period: str, industry: str):
    per = _period(result, period)
    ind = (per.get("industries") or {}).get(industry)
    if ind is None:
        raise DetailError(f"此期間沒有研究產業 {industry}")
    return per, ind, ind.get("portfolio_common") or {}


def _common_pool(rows_by_item: dict[str, list[dict]], pc: dict) -> tuple[set[str] | None, list[str]]:
    """Portfolio common pool = companies evaluable for every selecting item (stored list), from stored flags."""
    if not pc.get("enabled"):
        return None, []
    items = pc.get("items")
    if items is None:
        return None, ["portfolio_common.items（共同可評估母體的項目清單）"]
    codes = {r["code"] for rs in rows_by_item.values() for r in rs}
    ok = set(codes)
    for k in items:
        ev = {r["code"] for r in rows_by_item.get(k, []) if r.get("evaluable")}
        ok &= ev
    return ok, []


def _names(session, codes) -> dict[str, str]:
    from sqlalchemy import select

    from app.models import Company
    if session is None or not codes:
        return {}
    return dict(session.execute(select(Company.code, Company.name).where(Company.code.in_(list(codes)))).all())


def _load(result: dict, period: str, industry: str):
    rows, missing = _rows(result)
    if missing:
        return None, missing
    per, ind, pc = _context(result, period, industry)
    by_item: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["period_start"] == period and r["research_industry"] == industry:
            by_item[r["item_key"]].append(r)
    pool, miss2 = _common_pool(by_item, pc)
    return (per, ind, by_item, pool), miss2


def selection_detail(result: dict, period: str, industry: str, item: str, scope: str = "selected", session=None) -> dict:
    loaded, missing = _load(result, period, industry)
    meta = _item_meta(result, item)
    base = {"period": period, "industry": industry, "item": item, "item_name": meta.get("name") or item,
            "scope": scope, "missing_fields": missing, "columns": DETAIL_COLUMNS, "rows": []}
    if loaded is None:
        return base
    per, ind, by_item, pool = loaded
    if item not in (ind.get("items") or {}):
        base["not_applicable"] = True
        base["note"] = "此項目不適用於該產業（本次實驗未對此產業評估此項目）"
        return base
    out_item = ind["items"][item]
    pf = out_item.get("portfolio") or {}
    excluded = {x["code"]: x.get("excluded") or "未納入" for x in pf.get("excluded") or []}
    rows = by_item.get(item, [])
    rule = next((r.get("selection_rule") for r in rows if r.get("selection_rule")), None) or pf.get("rule")
    ranks = _rank(rows, rows[0].get("item_kind") if rows else meta.get("kind"),
                  rows[0].get("direction") if rows else meta.get("direction"))
    n_rank = len(ranks)
    names = _names(session, {r["code"] for r in rows})
    out = []
    for r in rows:
        c = _cell(r, out_item, pool, excluded, rule)
        out.append({"code": r["code"], "name": names.get(r["code"]), "item_key": item, "item_name": base["item_name"],
                    "value": r.get("value"), "rank": ranks.get(r["code"]), "rank_of": n_rank or None,
                    "industry_pct_rank": r.get("industry_pct_rank"), **c,
                    "in_common_return": r.get("in_common_return"), "return_pct": r.get("return_pct"),
                    "return_missing_reason": r.get("return_missing_reason"), "return_flags": r.get("return_flags") or None})
    n_sel = sum(x["status"] == "selected" for x in out)
    n_bt = sum(bool(x["in_backtest"]) for x in out)
    summary = {"selected": n_sel, "in_backtest": n_bt, "companies": len(out),
               "evaluable": sum(x["status"] != "unevaluable" for x in out),
               "pool": sum(bool(x["in_portfolio_pool"]) for x in out) if pf else None,
               "portfolio_selected": pf.get("selected"), "portfolio_pool": pf.get("pool"),
               "portfolio_invested": pf.get("invested_count"),
               "selects": any(r.get("selected") is not None for r in rows), "rule": rule}
    summary["consistent"] = (not pf.get("codes") and n_sel == 0 or sorted(pf.get("codes") or []) ==
                             sorted(x["code"] for x in out if x["status"] == "selected")) and \
                            (pf.get("invested_count") is None or pf["invested_count"] == n_bt)
    if scope == "selected":
        out = [x for x in out if x["status"] == "selected"]
    base.update(rows=out, summary=summary, rule=rule, as_of=period,
                common_pool_enabled=pool is not None,
                name_note="公司名稱取自目前的公司資料（僅作識別）；數值、入選與報酬皆為實驗執行時保存的結果。")
    return base


def selection_matrix(result: dict, period: str, industry: str, only_selected: bool = False, session=None) -> dict:
    loaded, missing = _load(result, period, industry)
    items_all = result.get("items") or {}
    base = {"period": period, "industry": industry, "missing_fields": missing, "items": [], "rows": [],
            "status_labels": STATUS_LABEL}
    if loaded is None:
        return base
    per, ind, by_item, pool = loaded
    keys = [k for k in items_all if not (items_all[k].get("condition_only"))]
    cols = []
    for k in keys:
        applicable = k in (ind.get("items") or {})
        pf = (ind["items"][k].get("portfolio") or {}) if applicable else {}
        rs = by_item.get(k, [])
        cols.append({"key": k, "name": items_all[k].get("name") or k, "kind": items_all[k].get("kind"),
                     "applicable": applicable, "selects": any(r.get("selected") is not None for r in rs),
                     "rule": next((r.get("selection_rule") for r in rs if r.get("selection_rule")), None) or pf.get("rule"),
                     "portfolio_selected": pf.get("selected"), "portfolio_pool": pf.get("pool")})
    codes = sorted({r["code"] for rs in by_item.values() for r in rs})
    names = _names(session, codes)
    index = {k: {r["code"]: r for r in by_item.get(k, [])} for k in keys}
    ranks = {}
    for col in cols:
        rs = by_item.get(col["key"], [])
        if rs:
            ranks[col["key"]] = _rank(rs, rs[0].get("item_kind"), rs[0].get("direction"))
    rows = []
    for code in codes:
        cells = {}
        for col in cols:
            k = col["key"]
            if not col["applicable"]:
                cells[k] = {"status": "not_applicable", "status_label": STATUS_LABEL["not_applicable"],
                            "reason": "本次實驗未對此產業評估此項目"}
                continue
            r = index[k].get(code)
            if r is None:
                cells[k] = {"status": "unevaluable", "status_label": STATUS_LABEL["unevaluable"],
                            "reason": "此企業沒有此項目的逐家紀錄"}
                continue
            pf = ind["items"][k].get("portfolio") or {}
            excluded = {x["code"]: x.get("excluded") or "未納入" for x in pf.get("excluded") or []}
            cells[k] = {**_cell(r, ind["items"][k], pool, excluded, col["rule"]), "value": r.get("value"),
                        "rank": ranks.get(k, {}).get(code), "industry_pct_rank": r.get("industry_pct_rank")}
        n = sum(c["status"] == "selected" for c in cells.values())
        if only_selected and n == 0:
            continue
        any_row = next((index[k][code] for k in keys if code in index.get(k, {})), {})
        rows.append({"code": code, "name": names.get(code), "n_selected": n, "cells": cells,
                     "return_pct": any_row.get("return_pct"), "return_flags": any_row.get("return_flags") or None})
    for col in cols:
        col["matrix_selected"] = sum(r["cells"][col["key"]]["status"] == "selected" for r in rows)
    base.update(items=cols, rows=rows, companies=len(codes), only_selected=only_selected)
    return base


def detail_csv(d: dict) -> tuple[list[str], list[dict]]:
    """English column names (pandas-friendly); same rows as shown, i.e. after the selected / all filter."""
    cols = ["period_start", "research_industry", "selection_rule"] + [c for c, _ in DETAIL_COLUMNS]
    rows = [{"period_start": d["period"], "research_industry": d["industry"], "selection_rule": d.get("rule"), **r}
            for r in d["rows"]]
    return cols, rows


def matrix_csv(d: dict) -> tuple[list[str], list[dict]]:
    """One row per company; one column per item holding the status code (selected / not_selected / unevaluable /
    stats_only / not_applicable)."""
    cols = ["period_start", "research_industry", "code", "name", "n_selected"] + [c["key"] for c in d["items"]]
    rows = [{"period_start": d["period"], "research_industry": d["industry"], "code": r["code"], "name": r["name"],
             "n_selected": r["n_selected"], **{c["key"]: r["cells"][c["key"]]["status"] for c in d["items"]}}
            for r in d["rows"]]
    return cols, rows
