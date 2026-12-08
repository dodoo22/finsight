"""Exports of a stored experiment: CSV tables, full JSON, and a Markdown report.

The report states settings, methods and the computed numbers only. It does not draw causal conclusions or
investment advice; statistical results are reported with sample size and p-value, and the limitations are
copied verbatim from the experiment.
"""

from __future__ import annotations

import csv
import io
import json

KIND_LABEL = {"backtest": "歷史策略驗證", "compare": "多策略比較", "conditions": "條件影響分析",
              "weights": "權重敏感度分析", "missing": "缺失資料處理比較"}


def _fmt(v, digits=2, suffix=""):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:,.{digits}f}{suffix}"
    return f"{v}{suffix}"


def _p(v):
    return "—" if v is None else (f"{v:.4f}" if v >= 0.0001 else "< 0.0001")


# ------------------------------------------------------------------ CSV
def tables(e) -> dict[str, tuple[list[str], list[list]]]:
    r = e.result
    t: dict[str, tuple[list[str], list[list]]] = {}
    if e.kind == "backtest":
        rows = []
        for per in r["periods"]:
            if not per.get("ok"):
                continue
            for x in per["selected"]:
                p = x["position"] or {}
                rows.append([per["period"]["start"], per["period"]["end"], x["code"], x["name"], x["industry"], x["score"],
                             x["rank"], x.get("f_score"), p.get("excluded") or "", p.get("entry_date"), p.get("entry_price"),
                             p.get("exit_date"), p.get("exit_price"), p.get("shares"), p.get("cost"), p.get("cash_dividends"),
                             p.get("final_value"), p.get("return_pct"), "；".join(p.get("flags") or [])])
        t["selected"] = (["選股日", "觀察結束", "代號", "名稱", "產業", "評分", "排名", "F-Score", "未投入原因", "買進日", "買進價",
                          "結束日", "結束價", "股數", "成本", "現金股利", "期末價值", "報酬率%", "資料提醒"], rows)
        t["summary"] = (["選股日", "觀察結束", "基準年度", "入選家數", "實際投入", "總報酬%", "年化%", "最大回撤%", "波動率%",
                         "Sharpe", "大盤總報酬%", "Spearman(分數,報酬)", "p 值", "樣本數"],
                        [[s.get("start"), s.get("end"), s.get("base_fy"), s.get("selected"), s.get("invested"),
                          s.get("total_return_pct"), s.get("annualized_pct"), s.get("max_drawdown_pct"), s.get("volatility_pct"),
                          s.get("sharpe"), s.get("benchmark_return_pct"), s.get("spearman_return"), s.get("spearman_p"),
                          s.get("population_n")] for s in r["summary"]])
        pop = []
        for per in r["periods"]:
            for x in (per.get("population") or {}).get("scatter", []):
                pop.append([per["period"]["start"], x["code"], x["name"], x["score"], x["return_pct"], x["roe_next"]])
        t["population"] = (["選股日", "代號", "名稱", "評分", "後續報酬率%", "下一年度 ROE%"], pop)
    elif e.kind == "compare":
        t["strategies"] = (["策略", "入選家數", "總報酬%", "年化%", "最大回撤%", "波動率%", "Sharpe", "樣本不足"],
                           [[s["name"], s.get("selected_count"), (s.get("portfolio") or {}).get("total_return_pct"),
                             (s.get("portfolio") or {}).get("annualized_pct"), (s.get("portfolio") or {}).get("max_drawdown_pct"),
                             (s.get("portfolio") or {}).get("volatility_pct"), (s.get("portfolio") or {}).get("sharpe"),
                             s.get("insufficient")] for s in r["strategies"] if not s.get("error")])
        t["selected"] = (["策略", "代號", "名稱", "評分", "報酬率%", "未投入原因"],
                         [[s["name"], x["code"], x["name"], x["score"], x["return_pct"], x["excluded"] or ""]
                          for s in r["strategies"] if not s.get("error") for x in s["positions"]])
    elif e.kind == "conditions":
        t["variants"] = (["變體", "類型", "條件", "設定值", "入選家數", "新增", "排除", "Jaccard", "總報酬%", "年化%", "最大回撤%",
                          "下一年度 ROE 中位數"],
                         [[v["name"], v["kind"], v.get("condition_id"), v.get("value"), v.get("selected_count"),
                           len(v.get("added") or []), len(v.get("removed") or []), v.get("jaccard_vs_base"),
                           (v.get("returns") or {}).get("total_return_pct"), (v.get("returns") or {}).get("annualized_pct"),
                           (v.get("returns") or {}).get("max_drawdown_pct"), (v.get("followup_next") or {}).get("roe")]
                          for v in r["variants"] if not v.get("error")])
    elif e.kind == "weights":
        t["base_ranking"] = (["排名", "代號", "名稱", "評分"], [[x["rank"], x["code"], x["name"], x["score"]] for x in r["base_ranking"]])
        if r.get("monte_carlo"):
            t["monte_carlo"] = (["代號", "名稱", "基準排名", "平均排名", "排名標準差", "最佳", "最差", "進入前 N 名頻率"],
                                [[x["code"], x["name"], x["base_rank"], x["mean_rank"], x["rank_std"], x["min_rank"],
                                  x["max_rank"], x["top_n_freq"]] for x in r["monte_carlo"]["companies"]])
        t["one_at_a_time"] = (["條件", "倍數", "前 N 名重疊率", "Spearman", "Kendall", "最大名次變動"],
                              [[x["label"], x["factor"], x["top_overlap"], x["spearman"], x["kendall"], x["max_rank_shift"]]
                               for x in r["one_at_a_time"]])
    elif e.kind == "missing":
        keys = ["zero", "available", "coverage", "interval_low", "interval_high"]
        t["companies"] = (["代號", "名稱", "缺失條件數"] + [f"分數_{k}" for k in keys] + [f"排名_{k}" for k in keys],
                          [[c["code"], c["name"], c["missing"]] + [c[k] for k in keys] + [c[f"rank_{k}"] for k in keys]
                           for c in r["companies"]])
        t["artificial"] = (["缺失比例", "方法", "Spearman", "前 N 名重疊率", "分數平均絕對誤差"],
                           [[a["rate"], m, v["spearman"], v["top_overlap"], v["mae_score"]]
                            for a in r["artificial"]["results"] for m, v in a["methods"].items()])
    return t


def to_csv(e, table: str) -> str:
    ts = tables(e)
    if table not in ts:
        raise KeyError(table)
    head, rows = ts[table]
    buf = io.StringIO()
    buf.write("﻿")  # Excel opens UTF-8 Chinese correctly with a BOM
    w = csv.writer(buf)
    w.writerow(head)
    w.writerows([["" if v is None else v for v in row] for row in rows])
    return buf.getvalue()


def to_json(e) -> str:
    return json.dumps({"id": e.id, "kind": e.kind, "name": e.name, "created_at": e.created_at.isoformat(),
                       "duration_s": e.duration_s, "seed": e.seed, "params": e.params, "meta": e.meta,
                       "summary": e.summary, "result": e.result}, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------ Markdown
def to_markdown(e) -> str:
    m, r = e.meta, e.result
    L = [f"# {e.name}", "", f"- 實驗類型：{KIND_LABEL.get(e.kind, e.kind)}", f"- 執行時間：{e.created_at.isoformat()}（耗時 {e.duration_s:.1f} 秒）",
         f"- 資料來源：{m.get('data_source_label')}（企業 {m.get('company_count')} 家，年度財報 {m.get('annual_range')}）"]
    if e.seed is not None:
        L.append(f"- 隨機種子：{e.seed}")
    L += ["", "## 策略與設定", ""]
    for s in m.get("strategies", []):
        L.append(f"- {s['name']}" + (f"（v{s['version']}）" if s.get("version") else ""))
    L += ["", "```json", json.dumps(e.params, ensure_ascii=False, indent=2), "```", ""]
    L += ["## 方法", ""] + [f"- {x}" for x in m.get("methods", [])] + [""]
    L += ["## 量化結果", ""]
    if e.kind == "backtest":
        L += ["| 選股日 | 觀察結束 | 基準年度 | 入選 | 總報酬 | 年化 | 最大回撤 | 波動率 | Sharpe | 大盤總報酬 | Spearman(分數,報酬) | p 值 | n |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for s in r["summary"]:
            if "error" in s:
                L.append(f"| {s['start']} | {s['end']} | 無法執行：{s['error']} |||||||||||")
                continue
            L.append(f"| {s['start']} | {s['end']} | {s['base_fy']} | {s['selected']} | {_fmt(s['total_return_pct'], 2, '%')} | "
                     f"{_fmt(s['annualized_pct'], 2, '%')} | {_fmt(s['max_drawdown_pct'], 2, '%')} | {_fmt(s['volatility_pct'], 2, '%')} | "
                     f"{_fmt(s['sharpe'])} | {_fmt(s['benchmark_return_pct'], 2, '%')} | {_fmt(s['spearman_return'], 3)} | "
                     f"{_p(s['spearman_p'])} | {_fmt(s['population_n'])} |")
        for per in r["periods"]:
            if not per.get("ok") or not per.get("population"):
                continue
            pop = per["population"]
            L += ["", f"### {per['period']['start']} 選股：分數分組（{pop['definition']}，n = {pop['n']}）", "",
                  "| 組別 | n | 分數範圍 | 報酬率中位數 | 報酬率平均 | 下一年度 ROE 中位數 |", "|---|---|---|---|---|---|"]
            for g in pop["groups"]:
                rng = "—" if not g["score_range"] else f"{g['score_range'][0]:.1f}–{g['score_range'][1]:.1f}"
                L.append(f"| {g['label']} | {g['n']} | {rng} | {_fmt(g['return']['median'], 2, '%')} | {_fmt(g['return']['mean'], 2, '%')} | "
                         f"{_fmt(g['roe_next']['median'], 2, '%')} |")
            k = pop["kruskal_return"]
            L.append("")
            L.append(f"- Kruskal–Wallis（三組報酬率）：H = {_fmt(k.get('statistic'), 3)}，p = {_p(k.get('p_value'))}")
            sr = pop["spearman_return"]
            L.append(f"- Spearman（評分 vs 後續報酬率）：ρ = {_fmt(sr.get('rho'), 3)}，p = {_p(sr.get('p_value'))}，n = {sr.get('n')}")
    elif e.kind == "compare":
        L += ["| 策略 | 入選 | 總報酬 | 年化 | 最大回撤 | 波動率 | Sharpe |", "|---|---|---|---|---|---|---|"]
        for s in r["strategies"]:
            if s.get("error"):
                L.append(f"| {s['name']} | 無法執行：{s['error']} ||||||")
                continue
            pf = s["portfolio"]
            L.append(f"| {s['name']}{'（樣本不足）' if s['insufficient'] else ''} | {s['selected_count']} | {_fmt(pf.get('total_return_pct'), 2, '%')} | "
                     f"{_fmt(pf.get('annualized_pct'), 2, '%')} | {_fmt(pf.get('max_drawdown_pct'), 2, '%')} | "
                     f"{_fmt(pf.get('volatility_pct'), 2, '%')} | {_fmt(pf.get('sharpe'))} |")
        b = r.get("benchmark") or {}
        L.append("")
        L.append(f"- 大盤基準：{_fmt(b.get('total_return_pct'), 2, '%')}" if b.get("available") else f"- 大盤基準：無法取得（{b.get('reason')}）")
        L.append(f"- 所有策略共同入選：{len(r['common'])} 家")
    elif e.kind == "conditions":
        L += ["| 變體 | 入選 | 新增 | 排除 | Jaccard | 總報酬 |", "|---|---|---|---|---|---|"]
        for v in r["variants"]:
            if v.get("error"):
                L.append(f"| {v['name']} | {v['error']} |||||")
                continue
            L.append(f"| {v['name']} | {v['selected_count']} | {len(v['added'])} | {len(v['removed'])} | {_fmt(v['jaccard_vs_base'], 3)} | "
                     f"{_fmt((v.get('returns') or {}).get('total_return_pct'), 2, '%')} |")
    elif e.kind == "weights":
        mc = r.get("monte_carlo")
        L.append(f"- 評分方式：{r['method']}；前 N 名：{r['top_n']}；母體：{r['population']} 家")
        if mc:
            L.append(f"- Monte Carlo {mc['n']} 次（種子 {mc['seed']}，幅度 ±{mc['spread']:.0%}）：前 N 名重疊率平均 "
                     f"{_fmt(mc['top_overlap']['mean'], 3)}；Spearman 平均 {_fmt(mc['spearman']['mean'], 3)}；"
                     f"Kendall 平均 {_fmt(mc['kendall']['mean'], 3)}")
            L.append(f"- 進入前 N 名頻率 ≥ 90% 的企業：{len(mc['stable'])} 家；原本在前 N 名但頻率 < 50%：{len(mc['sensitive'])} 家")
        for pr in r["methods"]["pairs"]:
            L.append(f"- {pr['a']} vs {pr['b']}：前 N 名重疊率 {_fmt(pr['top_overlap'], 3)}，Spearman {_fmt(pr['spearman'], 3)}，Kendall {_fmt(pr['kendall'], 3)}")
        L.append(f"- 註：{r['disclaimer']}")
    elif e.kind == "missing":
        for c in r["comparison"]:
            L.append(f"- {c['label']}：與現行方法的 Spearman {_fmt(c['spearman_vs_available'], 3)}，前 N 名重疊率 {_fmt(c['top_overlap'], 3)}")
        for a in r["artificial"]["results"]:
            parts = "；".join(f"{k} Spearman {_fmt(v['spearman'], 3)}／MAE {_fmt(v['mae_score'], 2)}" for k, v in a["methods"].items())
            L.append(f"- 人工缺失 {a['rate']:.0%}：{parts}；分數區間平均寬度 {_fmt(a['interval_width'], 2)}")
    L += ["", "## 限制", ""] + [f"- {x}" for x in m.get("limitations", [])]
    L += ["", "---", "", "本報告只呈現依設定計算出的數字。相關性不代表因果關係；歷史結果不代表未來表現，亦不構成投資建議。", ""]
    return "\n".join(L)
