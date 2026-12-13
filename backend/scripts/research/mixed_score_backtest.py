"""研究腳本：混合評分模型的產業研究回測（EXP04 用；模型定義在設定檔，程式不寫死策略或指標）。

流程（任何一步核對失敗都會停止，不寫入任何東西）：
1. 讀取來源實驗（例如 #27／#28）保存的參數、策略定義快照、項目設定與研究母體，用既有引擎
   app.lab.industry.run 完整重算一次，逐項核對入選名單、報酬、Sharpe、最大回撤、Rank IC 等與保存結果相同。
2. 由來源實驗保存的逐家資料取得每期「固定共同可評估母體」（依股票代號），並與重算結果核對。
3. 執行新實驗：保留設定檔指定的既有項目，加入混合評分項目。混合分數＝各組成訊號在固定母體內的平均名次
   百分位 × 權重之和（scripts/research/mixed_score.py），只在固定母體內有值；其餘選股、同分處理、回測、
   Rank IC、BH 校正、逐家 panel 全部由 app.lab.industry 的既有函式計算（只把混合分數當成一個
   「數值越高越好」的項目傳入，不修改引擎）。
4. 核對：每期固定母體＝新實驗實際母體；入選家數符合預期；既有項目的入選名單與績效與來源實驗相同；
   以 scipy rankdata 獨立重算混合分數與入選名單。
5. 寫入實驗紀錄（kind = industry，網站可直接開啟與匯出），並匯出 JSON、逐家 CSV、Markdown 報告、
   每日淨值 CSV 等到 <repo>/exports/<輸出資料夾>/<label>/（exports/ 不納入版本控制）。

執行（在 backend/ 目錄）：
    uv run python scripts/research/mixed_score_backtest.py scripts/research/exp04_config.json [--dry-run] [--only main]
--dry-run：只做重算與核對，不寫入實驗紀錄與檔案。
"""
from __future__ import annotations

import csv
import json
import sys
import time
from datetime import date
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mixed_score import mixed_scores
from scipy.stats import rankdata

from app import db
from app.api.lab import _clean
from app.indicators.dataset import get_dataset
from app.lab import export, industry
from app.lab.pit import pit_dataset
from app.lab.selection import cut_count
from app.models import Company, Experiment
from app.rules.validator import validate_definition

TOL = 1e-9
PF_FIELDS = ("pool", "selected", "total_return_pct", "annualized_pct", "volatility_pct", "sharpe", "max_drawdown_pct",
             "excess_vs_industry_pct", "excess_vs_market_pct", "invested_count", "excluded_count")
TARGETS = ("roe_next", "roa_next", "return_pct")


class CheckFailed(RuntimeError):
    pass


def same(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and abs(a - b) <= TOL * max(1.0, abs(a), abs(b))
    return a == b


# ------------------------------------------------------------------ rebuild a stored experiment
def load(session, eid: int) -> Experiment:
    e = session.get(Experiment, eid)
    if e is None or e.kind != "industry":
        raise CheckFailed(f"找不到產業研究實驗 #{eid}")
    return e


def build_items(e: Experiment, ds, keys: list[str] | None = None) -> dict[str, industry.Item]:
    defs = {s["key"]: s["definition"] for s in e.meta["strategies"] if s.get("definition")}
    avail = {f: len(p) for f, p in ds.periods.items()}
    out = {}
    for k, pub in e.result["items"].items():
        if keys is not None and k not in keys:
            continue
        d = None
        if pub["kind"] == "rules":
            v = validate_definition(defs[k], avail, ds.industries)
            if not v.valid:
                raise CheckFailed(f"#{e.id} 的策略快照 {k} 驗證失敗")
            d = v.definition
        out[k] = industry.Item(k, pub["name"], pub["kind"], d, metric=pub.get("metric"), direction=pub["direction"],
                               range=pub.get("range"), strategy_id=pub.get("strategy_id"), version=pub.get("version"),
                               data_status=pub["data_status"], unsupported_reason=pub.get("unsupported_reason"),
                               selection=pub.get("selection"), selection_default=pub.get("selection_default"),
                               override_note=pub.get("override_note"), condition_only=pub.get("condition_only", False))
    return out


def study_params(e: Experiment, items: dict, per_industry: dict) -> industry.StudyParams:
    p = e.params
    cond = p.get("conditions_strategy")
    cond_key = f"s{cond}" if cond is not None and f"s{cond}" in items else None
    return industry.StudyParams(
        industries=list(p["industries"]), codes={i: list(e.meta["classification"]["codes"][i]) for i in p["industries"]},
        periods=[(date.fromisoformat(x["start"]), date.fromisoformat(x["end"])) for x in p["periods"]],
        items=items, per_industry=per_industry, unified=e.meta["unified"], common_sample=p["common_sample"],
        capital=p["capital"], include_fees=p["include_fees"], include_dividends=p["include_dividends"], rf_pct=p["rf_pct"],
        methods=p["methods"], conditions_item=cond_key, min_selected=p["min_selected"])


def compare_items(new: dict, old: dict, keys: list[str], ind: str, what: str, with_q: bool) -> list[str]:
    errs = []
    for pn, po in zip(new["periods"], old["periods"]):
        a, b = pn["industries"][ind], po["industries"][ind]
        if not same(a["benchmark"]["total_return_pct"], b["benchmark"]["total_return_pct"]):
            errs.append(f"{what} {pn['start']} 產業基準報酬不同")
        for k in keys:
            x, y = a["items"][k], b["items"][k]
            px, py = x.get("portfolio") or {}, y.get("portfolio") or {}
            if px.get("codes") != py.get("codes"):
                errs.append(f"{what} {pn['start']} {k} 入選名單不同：{px.get('codes')} vs {py.get('codes')}")
            for f in PF_FIELDS:
                if not same(px.get(f), py.get(f)):
                    errs.append(f"{what} {pn['start']} {k} {f}：{px.get(f)} vs {py.get(f)}")
            for scope in ("own", "common"):
                for t in TARGETS:
                    rx, ry = (x.get(scope) or {}).get(t) or {}, (y.get(scope) or {}).get(t) or {}
                    for f in ("rho", "n", "p_value") + (("q_value",) if with_q else ()):
                        if not same(rx.get(f), ry.get(f)):
                            errs.append(f"{what} {pn['start']} {k} {scope}.{t}.{f}：{rx.get(f)} vs {ry.get(f)}")
    return errs


def panel_dicts(result: dict) -> list[dict]:
    cols = result["panel"]["columns"]
    return [dict(zip(cols, r)) for r in result["panel"]["rows"]]


def stored_pools(e: Experiment, ind: str) -> dict[str, set[str]]:
    """每期固定共同可評估母體：來源實驗保存的逐家資料中，所有選股項目都可評估的企業。"""
    ev: dict[tuple, bool] = {}
    for d in panel_dicts(e.result):
        if d["research_industry"] == ind:
            ev[(d["period_start"], d["code"], d["item_key"])] = d["evaluable"]
    out = {}
    for per in e.result["periods"]:
        pc = per["industries"][ind]["portfolio_common"]
        codes = e.meta["classification"]["codes"][ind]
        pool = {c for c in codes if all(ev.get((per["start"], c, k)) for k in pc["items"])}
        if len(pool) != pc["pool"]:
            raise CheckFailed(f"#{e.id} {per['start']}：由逐家資料還原的母體 {len(pool)} 家 ≠ 保存的 {pc['pool']} 家")
        out[per["start"]] = pool
    return out


# ------------------------------------------------------------------ one run
def run_one(cfg: dict, run: dict, ds, session, dry: bool) -> dict:
    ind = cfg["industry"]
    src = load(session, run["source_experiment"])
    log = [f"來源實驗 #{src.id}「{src.name}」"]
    if src.params["industries"] != [ind]:
        raise CheckFailed(f"#{src.id} 的研究產業不是只有 {ind}")
    keep = [x["key"] for x in cfg["keep_items"]]
    for x in cfg["keep_items"]:
        it = src.result["items"].get(x["key"])
        if it is None:
            raise CheckFailed(f"#{src.id} 沒有項目 {x['key']}")
        if "strategy_id" in x and (it["strategy_id"], it["version"]) != (x["strategy_id"], x["version"]):
            raise CheckFailed(f"#{src.id} 的 {x['key']} 是 ID {it['strategy_id']} v{it['version']}，設定檔要求 "
                              f"ID {x['strategy_id']} v{x['version']}")

    # 1. reproduce the source experiment with the existing engine
    t0 = time.time()
    rep = industry.run(ds, study_params(src, build_items(src, ds), src.result["per_industry"]))
    errs = compare_items(rep, src.result, list(src.result["items"]), ind, f"重現 #{src.id}", with_q=True)
    if errs:
        raise CheckFailed("來源實驗無法重現：\n" + "\n".join(errs[:30]))
    log.append(f"重現 #{src.id}：{len(src.result['items'])} 個項目 × {len(rep['periods'])} 期的入選名單、績效、"
               f"Rank IC（ρ、n、p、q）與產業基準全部相同（{time.time() - t0:.1f} 秒）")

    # 2. fixed common pool, by stock code
    pools = stored_pools(src, ind)
    rep_pools = stored_pools_from(rep, src, ind)
    for s, pool in pools.items():
        if pool != rep_pools[s]:
            raise CheckFailed(f"{s}：重算母體與 #{src.id} 保存的母體股票代號不同")
    if [len(pools[p["start"]]) for p in src.result["periods"]] != run["expected"]["pool"]:
        raise CheckFailed(f"固定母體家數 {[len(v) for v in pools.values()]} ≠ 預期 {run['expected']['pool']}")
    log.append("固定共同母體（依股票代號逐期核對，與重算一致）：" +
               "、".join(f"{s} {len(v)} 家" for s, v in pools.items()) + f"，共 {sum(len(v) for v in pools.values())} 筆")

    # 3. the new experiment
    items = build_items(src, ds, keep)
    spec = dict(src.meta["unified"]) | {"origin": "experiment"}
    mixed = {m["key"]: m for m in cfg["mixed"]}
    for m in cfg["mixed"]:
        for c in m["components"]:
            if c["item"] not in items:
                raise CheckFailed(f"{m['key']} 的組成訊號 {c['item']} 不在保留項目中")
        items[m["key"]] = industry.Item(m["key"], m["name"], "metric", direction="desc", selection=dict(spec),
                                        selection_default=dict(spec),
                                        override_note="混合評分（研究腳本計算）：固定母體內百分位加權，數值越高越優先")
    order = [k for k in cfg["order"] if k in items]
    p = study_params(src, items, {ind: order})
    state: dict = {"pct": {}, "scores": {}, "raw": {}}
    orig_period, orig_values = industry.run_period, industry._item_values

    def period(full, prm, start, end, cache, check=None):
        pds = pit_dataset(full, start)
        union = sorted({c for i in prm.industries for c in prm.codes.get(i, []) if c in pds.companies})
        pool = pools[start.isoformat()]
        comp_keys = sorted({c["item"] for m in mixed.values() for c in m["components"]})
        vals = {k: orig_values(pds, prm.items[k], union) for k in comp_keys}
        raw = {k: {c: (v[c]["value"] if v[c]["evaluable"] else None) for c in union} for k, v in vals.items()}
        state["raw"][start.isoformat()] = raw
        for mk, m in mixed.items():
            comps = {c["item"]: raw[c["item"]] for c in m["components"]}
            score, pct = mixed_scores(comps, {c["item"]: c["weight"] for c in m["components"]}, pool)
            state["scores"][(start.isoformat(), mk)] = score
            for ck, v in pct.items():
                state["pct"][(start.isoformat(), ck)] = v
        state["cur"] = start.isoformat()
        return orig_period(full, prm, start, end, cache, check)

    def item_values(pds, item, codes):
        if item.key not in mixed:
            return orig_values(pds, item, codes)
        sc = state["scores"][(state["cur"], item.key)]
        return {c: ({"value": sc[c], "evaluable": True, "eligible": True, "reason": None} if c in sc else
                    {"value": None, "evaluable": False, "eligible": False,
                     "reason": f"不在固定共同可評估母體（沿用實驗 #{src.id}）"}) for c in codes}

    t0 = time.time()
    with mock.patch.object(industry, "run_period", period), mock.patch.object(industry, "_item_values", item_values):
        res = industry.run(ds, p)
    duration = round(time.time() - t0, 2)

    # 4. checks
    errs = compare_items(res, src.result, keep, ind, f"EXP04 vs #{src.id}", with_q=False)
    if errs:
        raise CheckFailed("既有項目的結果與來源實驗不同：\n" + "\n".join(errs[:30]))
    log.append(f"既有項目 {', '.join(keep)}：各期入選名單與總報酬、年化報酬、波動率、Sharpe、最大回撤、超額報酬、"
               f"Rank IC（ρ、n、p）與 #{src.id} 相同（q 值因本次檢定組數不同而重新校正）")
    new_pools = stored_pools_from(res, None, ind)
    for k, per in enumerate(res["periods"]):
        s = per["start"]
        o = per["industries"][ind]
        if new_pools[s] != pools[s]:
            raise CheckFailed(f"{s}：EXP04 實際母體與固定母體股票代號不同")
        if o["common_sample"]["base"] != len(pools[s]):
            raise CheckFailed(f"{s}：共同有效樣本 {o['common_sample']['base']} ≠ 固定母體 {len(pools[s])}")
        for kk in order:
            if o["items"][kk]["portfolio"]["selected"] != run["expected"]["selected"][k]:
                raise CheckFailed(f"{s} {kk} 入選 {o['items'][kk]['portfolio']['selected']} 家 ≠ 預期 "
                                  f"{run['expected']['selected'][k]}")
        # independent recomputation of the mixed scores (scipy) and the selections
        pool = sorted(pools[s])
        raw = state["raw"][s]
        n_sel = cut_count(len(pool), p.rule())
        for mk, m in mixed.items():
            if any(raw[c["item"]][x] is None for c in m["components"] for x in pool):
                raise CheckFailed(f"{s} {mk}：固定母體中有缺值")
            pct = {c["item"]: rankdata([raw[c["item"]][x] for x in pool], method="average") / len(pool)
                   for c in m["components"]}
            want = {x: sum(c["weight"] * pct[c["item"]][i] for c in m["components"]) for i, x in enumerate(pool)}
            got = state["scores"][(s, mk)]
            if set(got) != set(pool) or any(abs(got[x] - want[x]) > 1e-12 for x in pool):
                raise CheckFailed(f"{s} {mk}：混合分數與 scipy 重算不同")
            exp_sel = [x for x, _ in sorted(((x, got[x]) for x in pool), key=lambda r: (-r[1], r[0]))[:n_sel]]
            if o["items"][mk]["portfolio"]["codes"] != exp_sel:
                raise CheckFailed(f"{s} {mk}：入選名單與獨立重算不同")
    log.append("混合分數：以 scipy rankdata(method='average')/n 獨立重算，三期 × 三模型全部一致（差 < 1e-12）；"
               "入選名單＝依分數由高至低、同分依股票代號取前 N 家，與引擎結果一致")
    log.append("評分與選股只使用選股日可得的分數與指標值；後續報酬只在選股完成後用於 Rank IC 與績效")
    if dry:
        return {"run": run["label"], "log": log, "saved": None}

    # 5. save the experiment and export files
    meta = json.loads(json.dumps(src.meta))
    meta["strategies"] = [s_ for s_ in meta["strategies"] if s_["key"] in keep]
    meta["items"] = res["items"]
    meta["candidates"] = {ind: order}
    meta["rules"] = res["rules"]
    meta["methods"] = list(meta["methods"]) + [
        ("混合評分：各組成訊號在固定共同可評估母體內的平均名次百分位（同值取平均名次，等同 pandas "
         "rank(method='average', pct=True)），依固定權重加總；數值越高越優先。缺少任一組成訊號的企業不參與（本次固定母體無缺值）。"),
        f"固定共同可評估母體沿用實驗 #{src.id} 實際使用的企業（依股票代號逐期核對）。",
        "混合分數由研究腳本 backend/scripts/research/mixed_score_backtest.py 計算，選股、同分、回測、Rank IC 由既有引擎計算。"]
    meta["limitations"] = list(cfg["limitations"]) + list(meta["limitations"])
    meta["mixed_scores"] = {"definitions": cfg["mixed"], "fixed_pool_from": src.id,
                            "fixed_pool": {s: sorted(v) for s, v in pools.items()}, "verification": log,
                            "script": "backend/scripts/research/mixed_score_backtest.py", "study": cfg["study"]}
    params = json.loads(json.dumps(src.params))
    params["strategies"] = [x for x in params["strategies"]
                            if (x.get("baseline") or f"s{x.get('strategy_id')}") in keep]
    params["common_metrics"] = [m for m in params["common_metrics"] if f"metric:{m}" in keep]
    params["industry_metrics"] = {ind: [m for m in params["industry_metrics"].get(ind, []) if f"metric:{m}" in keep]}
    params["mixed_scores"] = cfg["mixed"]
    params["fixed_pool_from"] = src.id
    summary = {"industries": [i["name"] for i in res["industries"]], "periods": len(res["periods"]),
               "items": len(res["items"]), "tests": res["tests"], "comparison_mode": params["comparison_mode"]}
    e = Experiment(kind="industry", name=run["name"], params=_clean(params), meta=_clean(meta), summary=_clean(summary),
                   result=_clean(res), seed=None, duration_s=duration)
    session.add(e)
    session.commit()
    out = REPO / "exports" / cfg.get("output", "exp04") / run["label"]
    write_files(cfg, run, e, res, state, pools, ind, order, out, session)
    log.append(f"已儲存為實驗 #{e.id}；檔案：{out}")
    return {"run": run["label"], "log": log, "saved": e.id, "out": str(out)}


def stored_pools_from(result: dict, src: Experiment | None, ind: str) -> dict[str, set[str]]:
    ev: dict[tuple, bool] = {}
    for d in panel_dicts(result):
        if d["research_industry"] == ind:
            ev[(d["period_start"], d["code"], d["item_key"])] = d["evaluable"]
    out = {}
    for per in result["periods"]:
        pc = per["industries"][ind]["portfolio_common"]
        codes = {c for (s, c, _) in ev if s == per["start"]}
        out[per["start"]] = {c for c in codes if all(ev.get((per["start"], c, k)) for k in pc["items"])}
        if len(out[per["start"]]) != pc["pool"]:
            raise CheckFailed(f"{per['start']}：母體家數不一致")
    return out


# ------------------------------------------------------------------ files
def write_csv(path: Path, header: list[str], rows: list[list]):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_files(cfg, run, e, res, state, pools, ind, order, out: Path, session):
    out.mkdir(parents=True, exist_ok=True)
    names = dict(session.query(Company.code, Company.name).all())
    label = {x["key"]: x["label"] for x in cfg["keep_items"]} | {m["key"]: m["label"] for m in cfg["mixed"]}
    comp_keys = sorted({c["item"] for m in cfg["mixed"] for c in m["components"]})
    (out / f"exp{e.id}_full.json").write_text(export.to_json(e), encoding="utf-8")
    panel = panel_dicts(res)
    by = {(d["period_start"], d["code"], d["item_key"]): d for d in panel if d["research_industry"] == ind}

    # per-company (wide): one row per period × company in the industry
    head = ["experiment_id", "period_start", "period_end", "base_fiscal_year", "code", "company_name", "in_fixed_pool"]
    for k in order:
        head += [f"{label[k]}_value", f"{label[k]}_rank_in_pool", f"{label[k]}_selected"]
    head += [f"pct_{label[k]}" for k in comp_keys]
    head += ["in_common_return", "roe_next", "roa_next", "return_pct", "return_missing_reason", "return_flags"]
    rows = []
    for per in res["periods"]:
        s = per["start"]
        o = per["industries"][ind]
        pool = pools[s]
        ranks = {}
        for k in order:
            vals = sorted(((by[(s, c, k)]["value"], c) for c in pool), key=lambda r: (-r[0], r[1]))
            ranks[k] = {c: i + 1 for i, (_, c) in enumerate(vals)}
        for c in e.meta["classification"]["codes"][ind]:
            base = by[(s, c, order[0])]
            r = [e.id, s, per["end"], base["base_fiscal_year"], c, names.get(c, ""), c in pool]
            for k in order:
                d = by[(s, c, k)]
                r += [d["value"], ranks[k].get(c), c in set(o["items"][k]["portfolio"]["codes"])]
            r += [state["pct"].get((s, k), {}).get(c) for k in comp_keys]
            r += [base["in_common_return"], base["roe_next"], base["roa_next"], base["return_pct"],
                  base["return_missing_reason"], base["return_flags"]]
            rows.append(r)
    write_csv(out / f"exp{e.id}_companies.csv", head, rows)

    # model × period summary, selections with threshold / ties, daily NAV
    srows, lrows, nrows = [], [], []
    for per in res["periods"]:
        s, o = per["start"], per["industries"][ind]
        b = o["benchmark"]
        srows.append([e.id, s, per["end"], "IND_BENCH", "industry_benchmark", o["n"], b.get("invested_count"),
                      b["total_return_pct"], None, b["annualized_pct"],
                      b["volatility_pct"], b["sharpe"], b["max_drawdown_pct"]] + [None] * 12)
        for x in b["nav"]:
            nrows.append([e.id, s, "IND_BENCH", "industry_benchmark", x["date"], x["value"], x.get("cum_return_pct")])
        for k in order:
            it, pf = o["items"][k], o["items"][k]["portfolio"]
            rc = (it.get("common") or {}).get("return_pct") or {}
            pool = sorted(pools[s])
            vals = sorted(((by[(s, c, k)]["value"], c) for c in pool), key=lambda r: (-r[0], r[1]))
            chosen = set(pf["codes"])
            thr = vals[len(chosen) - 1][0] if chosen else None
            tied = sum(v == thr for v, _ in vals)
            tied_in = sum(v == thr for v, c in vals if c in chosen)
            srows.append([e.id, s, per["end"], label[k], it["key"], pf["pool"], pf["selected"], pf["total_return_pct"],
                          pf.get("excess_vs_industry_pct"), pf["annualized_pct"], pf["volatility_pct"], pf["sharpe"],
                          pf["max_drawdown_pct"], pf.get("excess_vs_market_pct"), rc.get("rho"), rc.get("n"),
                          rc.get("p_value"), rc.get("q_value"), thr, tied, tied_in, pf.get("insufficient"),
                          pf.get("excluded_count"), "；".join(f"{x['code']}:{'/'.join(x['flags'])}" for x in pf.get("flags") or []),
                          pf.get("rule")])
            for i, (v, c) in enumerate(vals):
                d = by[(s, c, k)]
                lrows.append([e.id, s, label[k], k, i + 1, c, names.get(c, ""), v, c in chosen, v == thr,
                              d["return_pct"], d["return_missing_reason"], d["return_flags"]])
            for x in pf["nav"]:
                nrows.append([e.id, s, label[k], k, x["date"], x["value"], x.get("cum_return_pct")])
    write_csv(out / f"exp{e.id}_summary.csv",
              ["experiment_id", "period_start", "period_end", "model", "item_key", "pool", "selected", "total_return_pct",
               "excess_vs_industry_pct", "annualized_pct", "volatility_pct", "sharpe", "max_drawdown_pct",
               "excess_vs_market_pct", "rank_ic_common_return", "rank_ic_n", "rank_ic_p", "rank_ic_q",
               "threshold_value", "tied_at_threshold", "tied_selected", "insufficient", "excluded_count",
               "return_flags_selected", "selection_rule"], srows)
    write_csv(out / f"exp{e.id}_selections.csv",
              ["experiment_id", "period_start", "model", "item_key", "rank_in_pool", "code", "company_name", "value",
               "selected", "at_threshold", "return_pct", "return_missing_reason", "return_flags"], lrows)
    write_csv(out / f"exp{e.id}_nav_daily.csv",
              ["experiment_id", "period_start", "model", "item_key", "date", "value", "cum_return_pct"], nrows)
    write_csv(out / f"exp{e.id}_panel_long.csv", res["panel"]["columns"], res["panel"]["rows"])
    md = export.to_markdown(e)
    md += "\n\n## 混合評分研究（研究腳本）\n\n" + "\n".join(f"- {x}" for x in e.meta["mixed_scores"]["verification"])
    md += "\n\n### 模型\n\n" + "\n".join(
        f"- {m['name']}（" + "、".join(f"{c['item']} × {c['weight']}" for c in m["components"]) + "）"
        for m in cfg["mixed"])
    md += "\n\n### 各期結果（固定共同母體；Rank IC＝共同有效樣本的 Spearman ρ 對後續報酬）\n\n"
    md += "| 期間 | 模型 | 入選／母體 | 總報酬 | 相對產業基準 | 年化 | 波動率 | Sharpe | 最大回撤 | Rank IC (n, p, q) | 門檻／同分 |\n"
    md += "|---|---|---|---|---|---|---|---|---|---|---|\n"
    f2 = lambda v, s="": "—" if v is None else f"{v:.2f}{s}"
    for r in srows:
        if r[3] == "IND_BENCH":
            md += f"| {r[1]} | 產業基準 | —／{r[6]} | {f2(r[7], '%')} | — | {f2(r[9], '%')} | {f2(r[10], '%')} | {f2(r[11])} | {f2(r[12], '%')} | — | — |\n"
        else:
            ic = "—" if r[14] is None else f"{r[14]:.3f} ({r[15]}, {r[16]:.3g}, {r[17]:.3g})"
            md += (f"| {r[1]} | {r[3]} | {r[6]}／{r[5]} | {f2(r[7], '%')} | {f2(r[8], '%')} | {f2(r[9], '%')} | "
                   f"{f2(r[10], '%')} | {f2(r[11])} | {f2(r[12], '%')} | {ic} | {r[18]:.4g}；{r[20]}/{r[19]} |\n")
    md += "\n### 研究限制\n\n" + "\n".join(f"- {x}" for x in cfg["limitations"]) + "\n"
    (out / f"exp{e.id}_report.md").write_text(md, encoding="utf-8")


def main():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    only = args[args.index("--only") + 1] if "--only" in args else None
    cfg_path = next(a for a in args if a.endswith(".json"))
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    ds = get_dataset()
    if ds.source != "finmind":
        raise SystemExit("資料來源不是 FinMind 真實資料")
    results = []
    with db.SessionLocal() as session:
        for run in cfg["runs"]:
            if only and run["label"] != only:
                continue
            try:
                results.append(run_one(cfg, run, ds, session, dry))
            except CheckFailed as err:
                print(f"[停止] {run['label']}：{err}")
                raise SystemExit(1) from None
    for r in results:
        print(f"== {r['run']}" + (f" → 實驗 #{r['saved']}" if r["saved"] else "（dry run，未寫入）"))
        for line in r["log"]:
            print("  -", line)


if __name__ == "__main__":
    main()
