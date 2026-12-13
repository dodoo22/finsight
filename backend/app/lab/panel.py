"""Company-level panel export of a stored backtest / comparison (one row = one company × one selection period).

Rebuilt from the experiment's stored settings and stored strategy definitions with the same code that ran it
(point-in-time cut, rule engine, Piotroski, single-metric ranking, common valid sample, portfolio returns).
Nothing is imputed: a value that cannot be computed is left empty and the reason is written next to it.

Column prefixes
    (none)  identification and research settings
    pit_    features available on the selection date (statements whose statutory deadline had passed)
    <key>_  each strategy's evaluation on the selection date (rules / Piotroski / ranking)
    post_   outcomes observed after the selection date (returns, next-year ROE / ROA)
"""

from __future__ import annotations

import csv
import io
from datetime import date

from app.indicators.dataset import Dataset
from app.lab import compare, metric_rank, piotroski, portfolio
from app.lab.backtest import BacktestParams, evaluable, run_period, score_rows, strategy_kind
from app.lab.pit import available_on, pit_dataset
from app.lab.selection import PIOTROSKI_ID, is_complete
from app.rules.schema import StrategyDefinition, iter_conditions

PIT_METRICS = [("roe", "ROE（%）"), ("roa", "ROA（%）"), ("total_assets", "總資產（千元）"),
               ("debt_ratio", "負債比率（%）"), ("operating_cash_flow", "營業活動現金流（千元）")]


def prefix(s: dict) -> str:
    k = s["key"]
    if k == PIOTROSKI_ID:
        return "piotroski"
    if metric_rank.is_key(k):
        m, d = metric_rank.parse(k)
        return f"rank_{m}_{d}"
    return f"s{s['id']}" if s.get("id") else "draft"


def _b(v):
    return None if v is None else bool(v)


def build(full: Dataset, strategies: list[dict], periods: list[tuple[date, date]], base: BacktestParams,
          common_only: bool = False, experiment_id: int | None = None, progress=None) -> tuple[list[str], list[dict], list[dict]]:
    """strategies: [{key, name, id?, definition: StrategyDefinition | 'piotroski' | 'metric:…'}].
    Returns (columns, rows, column dictionary)."""
    cols: list[str] = []
    doc: list[dict] = []

    def col(name, desc, timing, unit=""):
        if name not in cols:
            cols.append(name)
            doc.append({"column": name, "description": desc, "timing": timing, "unit": unit})

    col("experiment_id", "實驗紀錄編號", "識別")
    col("period_start", "選股日", "識別")
    col("period_end", "觀察期結束日", "識別")
    col("code", "股票代號", "識別")
    col("name", "公司名稱", "識別")
    col("industry", "產業", "識別")
    col("market", "市場", "識別")
    col("pit_fiscal_year", "選股日可取得的最新年度財報年度", "選股日可得")
    for k, lbl in PIT_METRICS:
        col(f"pit_{k}", f"{lbl}，選股日可取得的最新年度財報", "選股日可得", lbl.split("（")[1].rstrip("）"))
    col("pit_missing_reasons", "上列選股日特徵無法計算的原因（指標：原因）", "選股日可得")
    col("pit_f_score", "Piotroski F-Score（0–9，九項訊號皆有資料才計算）", "選股日可得", "分")
    col("pit_f_signals_available", "Piotroski 九項訊號中有資料的項數", "選股日可得", "項")
    col("pit_f_missing_signals", "Piotroski 無資料的訊號", "選股日可得")
    col("in_common_sample", "是否屬於共同有效樣本（未啟用共同有效樣本時為空）", "研究設定")
    pfx = {s["key"]: prefix(s) for s in strategies}
    for s in strategies:
        p, kind = pfx[s["key"]], strategy_kind(s["definition"])
        nm = s["name"]
        col(f"{p}_in_universe", f"{nm}：是否在策略適用範圍與篩選的產業／市場內", "選股日可得", "bool")
        col(f"{p}_evaluable", f"{nm}：此策略能否評估（共同有效樣本用的定義）", "選股日可得", "bool")
        if kind == "rules":
            col(f"{p}_hard_status", f"{nm}：硬性條件結果 pass／fail／missing（無硬性條件時為 pass）", "選股日可得")
            col(f"{p}_hard_pass", f"{nm}：是否通過硬性條件（missing 時為空）", "選股日可得", "bool")
            col(f"{p}_classification", f"{nm}：分類 full 完全符合／partial 部分符合／insufficient 資料不足／fail 不符合", "選股日可得")
            col(f"{p}_score", f"{nm}：個人化分數 0–100 = 100 × Σ(權重×達成度) ÷ 可評估條件權重（缺失條件不計入分母）", "選股日可得", "分")
            col(f"{p}_points", f"{nm}：符合的條件數（等權重二元評分時即總分點數）", "選股日可得", "項")
            col(f"{p}_failed", f"{nm}：未符合的條件數", "選股日可得", "項")
            col(f"{p}_missing", f"{nm}：資料不足／無法評估的條件數", "選股日可得", "項")
            for c, _ in iter_conditions(s["definition"].root):
                col(f"{p}_{c.id}", f"{nm}：條件 {c.id}「{c.label or c.id}」判定 pass／fail／missing（{'硬性' if c.type == 'hard' else '軟性'}）",
                    "選股日可得")
            col(f"{p}_missing_reasons", f"{nm}：資料不足條件的原因（條件代號：原因）", "選股日可得")
        elif kind == "piotroski":
            col(f"{p}_eligible", f"{nm}：九項訊號皆有資料（F-Score 見 pit_f_score）", "選股日可得", "bool")
        else:
            col(f"{p}_value", f"{nm}：排名用的指標原始值（負值保留）", "選股日可得")
            col(f"{p}_percentile", f"{nm}：原始值在有效樣本中的百分位（100 = 排序最前，同值同分）", "選股日可得", "分")
            col(f"{p}_missing_reason", f"{nm}：指標無法計算的原因", "選股日可得")
        col(f"{p}_selected", f"{nm}：是否入選投資組合", "研究設定", "bool")
        col(f"{p}_selection_rank", f"{nm}：入選名單中的順位（未入選為空）", "研究設定")
        col(f"{p}_in_analysis_population", f"{nm}：是否在相關分析母體內（規則策略＝通過硬性條件且有分數；勾選「僅納入所有條件皆可評估」時另需全部條件可評估；共同有效樣本啟用時另需屬於共同樣本）", "研究設定", "bool")
        col(f"{p}_exclusion_reason", f"{nm}：不在分析母體或無法評估的原因", "研究設定")
    col("post_next_fiscal_year", "隔年財報年度（只計入觀察期結束前已到法定公告期限者）", "後續觀察")
    col("post_roe_next", "隔年 ROE（%）", "後續觀察", "%")
    col("post_roa_next", "隔年 ROA（%）", "後續觀察", "%")
    col("post_next_missing_reason", "隔年 ROE／ROA 無法取得的原因", "後續觀察")
    col("post_return_pct", "選股日（或之後第一個交易日）收盤買進持有至觀察期結束的個股報酬（含股利設定依實驗，未扣交易成本）",
        "後續觀察", "%")
    col("post_entry_date", "報酬計算的買進日", "後續觀察")
    col("post_exit_date", "報酬計算的結束日", "後續觀察")
    col("post_return_missing_reason", "無法計算後續報酬的原因", "後續觀察")
    col("post_return_flags", "股本變動、資料缺口等提醒", "後續觀察")

    out: list[dict] = []
    for pi, (start, end) in enumerate(periods):
        if progress:
            progress(f"期間 {pi + 1}/{len(periods)}：{start} → {end}", pi, len(periods))
        p = BacktestParams(**{**base.__dict__, "as_of": start, "end": end})
        try:
            pds = pit_dataset(full, start, p.fy_start, p.fy_end)
        except ValueError:
            continue
        if common_only:
            _, scored, restrict = compare.common_sample(full, strategies, p)
        else:
            scored, restrict = {}, None
            for s in strategies:
                try:
                    scored[s["key"]] = score_rows(full, s["definition"], p)
                except ValueError:
                    pass
        runs, by_code = {}, {}
        for s in strategies:
            if s["key"] not in scored:
                continue
            r = run_period(full, s["definition"], p, with_population=False, scored=scored[s["key"]], restrict=restrict)
            runs[s["key"]] = {"selected": {x["code"]: k for k, x in enumerate(r["selected"], start=1)}}
            by_code[s["key"]] = {row["code"]: row for row in scored[s["key"]][1]}
        codes = sorted(set().union(*(set(v) for v in by_code.values()))) if by_code else []
        labels = full.periods["annual"]
        base_fy = pds.periods["annual"][-1]
        b = labels.index(base_fy) if base_fy in labels else None
        nxt = b + 1 if b is not None and b + 1 < len(labels) and available_on(int(labels[b + 1]), 0) <= end else None
        i = pds.latest_index("annual")
        for code in codes:
            co = full.companies[code]
            row = {"experiment_id": experiment_id, "period_start": start.isoformat(), "period_end": end.isoformat(),
                   "code": code, "name": co.name, "industry": co.industry, "market": co.market, "pit_fiscal_year": base_fy}
            why = []
            for k, _ in PIT_METRICS:
                pt = pds.point(code, k, "annual", i)
                row[f"pit_{k}"] = pt.value
                if pt.value is None:
                    why.append(f"{k}：{pt.reason or '資料不足'}")
            row["pit_missing_reasons"] = "；".join(why) or None
            f = piotroski.fscore(pds, code)
            row["pit_f_score"] = f["f_score"] if f["complete"] else None
            row["pit_f_signals_available"] = f["available"]
            row["pit_f_missing_signals"] = "、".join(k for k, v in f["signals"].items() if v is None) or None
            row["in_common_sample"] = (code in restrict) if restrict is not None else None
            for s in strategies:
                pf, kind = pfx[s["key"]], strategy_kind(s["definition"])
                r = by_code.get(s["key"], {}).get(code)
                row[f"{pf}_in_universe"] = r is not None
                if r is None:
                    row[f"{pf}_exclusion_reason"] = "不在策略適用範圍或篩選的產業／市場內"
                    continue
                ev = evaluable(r, kind, p.selection)
                row[f"{pf}_evaluable"] = ev
                sel = runs[s["key"]]["selected"]
                row[f"{pf}_selected"] = code in sel
                row[f"{pf}_selection_rank"] = sel.get(code)
                reason = None
                if kind == "rules":
                    hs = r["hard_status"]
                    row[f"{pf}_hard_status"] = hs
                    row[f"{pf}_hard_pass"] = None if hs == "missing" else hs == "pass"
                    row[f"{pf}_classification"] = r["classification"]
                    row[f"{pf}_score"] = r["score"]
                    row[f"{pf}_points"], row[f"{pf}_failed"], row[f"{pf}_missing"] = r["passed"], r["failed"], r["missing"]
                    miss = []
                    for cid, c in r["conditions"].items():
                        row[f"{pf}_{cid}"] = c["status"]
                        if c["status"] == "missing":
                            miss.append(f"{cid}：{c.get('reason') or '資料不足'}")
                    row[f"{pf}_missing_reasons"] = "；".join(miss) or None
                    in_pop = r["score"] is not None and (p.population == "all_scored" or r["classification"] in ("full", "partial"))
                    if not in_pop:
                        reason = ("未通過硬性條件" if r["classification"] == "fail" else
                                  "硬性條件資料不足" if r["classification"] == "insufficient" else "沒有可評估的評分條件")
                    elif p.selection.require_complete and not is_complete(r):
                        in_pop = False
                        reason = "有條件無法評估（已勾選「僅納入所有條件皆可評估的企業」）"
                elif kind == "piotroski":
                    row[f"{pf}_eligible"] = r["classification"] != "insufficient"
                    in_pop = r["score"] is not None
                    if not in_pop:
                        reason = "Piotroski 九項訊號不齊全"
                else:
                    row[f"{pf}_value"] = r["metric_value"]
                    row[f"{pf}_percentile"] = r["score"]
                    row[f"{pf}_missing_reason"] = r["missing_reason"]
                    in_pop = r["metric_value"] is not None
                    if not in_pop:
                        reason = f"指標無法計算：{r['missing_reason']}"
                if restrict is not None and code not in restrict:
                    in_pop = False
                    reason = reason or "不屬於共同有效樣本（其他策略無法評估）"
                row[f"{pf}_in_analysis_population"] = in_pop
                row[f"{pf}_exclusion_reason"] = reason
            if nxt is not None:
                row["post_next_fiscal_year"] = labels[nxt]
                why = []
                for k, c in (("roe", "post_roe_next"), ("roa", "post_roa_next")):
                    pt = full.point(code, k, "annual", nxt)
                    row[c] = pt.value
                    if pt.value is None:
                        why.append(f"{k}：{pt.reason or '資料不足'}")
                row["post_next_missing_reason"] = "；".join(why) or None
            else:
                row["post_next_missing_reason"] = f"觀察期結束（{end}）前 FY{int(base_fy) + 1} 年報尚未到公告期限"
            sr = portfolio.stock_return(code, start, end, p.include_dividends)
            row["post_return_pct"] = sr["return_pct"]
            row["post_entry_date"], row["post_exit_date"] = sr.get("entry"), sr.get("exit")
            row["post_return_missing_reason"] = sr.get("reason") if sr["return_pct"] is None else None
            row["post_return_flags"] = "；".join(sr.get("flags") or []) or None
            out.append(row)
    return cols, out, doc


def to_csv(cols: list[str], rows: list[dict]) -> str:
    """UTF-8 without BOM (pandas.read_csv reads it as is); empty cell = missing value; booleans True / False."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow(["" if r.get(c) is None else r[c] for c in cols])
    return buf.getvalue()


def dictionary_csv(doc: list[dict], notes: list[str]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["column", "description", "timing", "unit"])
    for d in doc:
        w.writerow([d["column"], d["description"], d["timing"], d["unit"]])
    for n in notes:
        w.writerow(["#note", n, "", ""])
    return buf.getvalue()
