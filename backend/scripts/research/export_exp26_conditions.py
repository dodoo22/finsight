"""一次性匯出：產業研究實驗的逐家「策略條件評估」資料（預設實驗 #26、策略項目 s8）。

實驗本身只保存了每家企業的策略總分（result.panel）與條件的彙總統計（result.periods[].industries[].conditions），
沒有保存逐家、逐條件的判定結果。本腳本用「實驗保存的」策略定義快照（meta.strategies）、研究母體
（meta.classification.codes）與選股日（params.periods），以研究引擎相同的函式重新評估條件：
    pit_dataset(full, 選股日) → selection.score_strategy(…, codes=所有研究產業的企業)
（與 app/lab/industry.py::run_period / _item_values 相同的呼叫方式），再逐筆核對重新計算的總分與實驗保存的分數。

只讀取資料庫，不修改策略、公式、回測邏輯或歷史實驗。

執行（在 backend/ 目錄；說明、欄位定義與重現方式見同目錄 README.md）：
    uv run python scripts/research/export_exp26_conditions.py [實驗ID] [策略項目key] [--out 輸出目錄]
預設：實驗 26、項目 s8、輸出到 <repo>/exports/exp{實驗ID}_conditions/（已列入 .gitignore，不提交）。
"""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))  # so `app` imports work without PYTHONPATH

from app.config import get_settings
from app.indicators.dataset import get_dataset
from app.lab.pit import pit_dataset
from app.lab.selection import score_strategy
from app.rules.schema import Condition, Group
from app.rules.validator import validate_definition

args = sys.argv[1:]
OUT_ARG = None
if "--out" in args:
    k = args.index("--out")
    OUT_ARG = args[k + 1]
    del args[k:k + 2]
EXP_ID = int(args[0]) if len(args) > 0 else 26
ITEM = args[1] if len(args) > 1 else "s8"
OUT = Path(OUT_ARG).resolve() if OUT_ARG else REPO / "exports" / f"exp{EXP_ID}_conditions"
OUT.mkdir(parents=True, exist_ok=True)
assert get_settings().database_url.startswith("sqlite:///"), "只支援 SQLite 資料庫"
DB = Path(get_settings().database_url.removeprefix("sqlite:///"))
TOL = 0.01  # 實驗保存的分數四捨五入到小數 2 位

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
row = con.execute("select kind, name, params, meta, result from experiments where id=?", (EXP_ID,)).fetchone()
assert row, f"找不到實驗 {EXP_ID}"
kind, exp_name, params, meta, result = row[0], row[1], *map(json.loads, row[2:])
assert kind == "industry", f"實驗 {EXP_ID} 不是產業研究（{kind}）"
names = dict(con.execute("select code, name from companies"))

# ---- 實驗保存的策略定義快照（不讀目前的策略表）
snap = next(s for s in meta["strategies"] if s.get("key") == ITEM)
raw_def = snap["definition"]
ds = get_dataset()
assert ds.source == "finmind", "資料來源不是 FinMind 真實資料"
res = validate_definition(raw_def, {f: len(p) for f, p in ds.periods.items()}, ds.industries)
assert res.valid and res.definition is not None, res.public()
defn = res.definition
cur = con.execute("select definition from strategy_versions where strategy_id=? and version=?",
                  (snap["id"], snap["version"])).fetchone()
def _h(d): return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
snapshot_vs_current = ("一致" if cur and _h(json.loads(cur[0])) == _h(raw_def) else
                       "不一致（以實驗快照為準）" if cur else "目前資料庫沒有此版本（以實驗快照為準）")

# ---- 條件清單（依定義順序，帶群組）
conds: list[tuple[str, str, Condition]] = []
def walk(node, group_id=None, group_label=None):
    if isinstance(node, Group):
        gid, glabel = (node.id, node.label) if node.id != "root" else (None, None)
        for ch in node.children:
            walk(ch, gid or group_id, glabel or group_label)
    else:
        conds.append((group_id or "", group_label or "", node))
walk(defn.root)
soft_mode = defn.scoring.soft_mode

# ---- 實驗保存的逐家資料（panel，只取這個策略項目）
cols = result["panel"]["columns"]
panel = {}
for r in result["panel"]["rows"]:
    d = dict(zip(cols, r))
    if d["item_key"] == ITEM:
        panel[(d["period_start"], d["research_industry"], d["code"])] = d
# 投資組合共同母體：portfolio_common.items 全部可評估的企業（依實驗保存的 evaluable）
evaluable = {}
for r in result["panel"]["rows"]:
    d = dict(zip(cols, r))
    evaluable[(d["period_start"], d["research_industry"], d["code"], d["item_key"])] = d["evaluable"]

codes_by_ind: dict[str, list[str]] = meta["classification"]["codes"]
industries = params["industries"]
union = sorted({c for i in industries for c in codes_by_ind.get(i, [])})

wide, long_rows, issues = [], [], []
miss_counter, status_counter = Counter(), Counter()
for per in result["periods"]:
    start, end = per["start"], per["end"]
    pds = pit_dataset(ds, date.fromisoformat(start))
    scored = {r["code"]: r for r in score_strategy(pds, defn, codes={c for c in union if c in pds.companies})}
    for ind in industries:
        ind_res = per["industries"][ind]
        pc = ind_res.get("portfolio_common") or {}
        pc_items = pc.get("items") or []
        sel_codes = set(((ind_res["items"].get(ITEM) or {}).get("portfolio") or {}).get("codes") or [])
        for code in codes_by_ind.get(ind, []):
            p = panel.get((start, ind, code))
            s = scored.get(code)
            if p is None:
                issues.append(f"{start} {ind} {code}：實驗 panel 沒有這家（選股日資料集中不存在）")
                continue
            out = {
                "experiment_id": EXP_ID, "code": code, "company_name": names.get(code, ""),
                "research_industry": ind, "research_industry_name": p["research_industry_name"],
                "period_start": start, "period_end": end,
                "base_fiscal_year": p["base_fiscal_year"], "next_fiscal_year": p["next_fiscal_year"],
                "strategy_id": snap["id"], "strategy_version": snap["version"], "strategy_name": snap["name"],
            }
            n_eval = n_pass = n_fail = n_miss = 0
            w_eval = pts = 0.0
            for gid, glabel, c in conds:
                lf = (s or {}).get("conditions", {}).get(c.id) if s else None
                st = lf["status"] if lf else "not_scored"
                sat = lf.get("satisfaction") if lf else None
                reason = lf.get("reason") if lf and st == "missing" else None
                rcode = lf.get("reason_code") if lf and st == "missing" else None
                point = round(c.weight * sat, 6) if (st in ("pass", "fail") and sat is not None) else None
                if st in ("pass", "fail"):
                    n_eval += 1
                    if c.type == "soft" and sat is not None:
                        w_eval += c.weight
                        pts += c.weight * sat
                n_pass += st == "pass"; n_fail += st == "fail"; n_miss += st == "missing"
                status_counter[(c.id, st)] += 1
                if st == "missing":
                    miss_counter[(c.id, rcode, reason)] += 1
                out[f"{c.id}_status"] = st
                out[f"{c.id}_satisfaction"] = sat
                out[f"{c.id}_points"] = point
                out[f"{c.id}_missing_code"] = rcode
                out[f"{c.id}_missing_reason"] = reason
                long_rows.append({
                    "experiment_id": EXP_ID, "code": code, "research_industry": ind, "period_start": start,
                    "period_end": end, "strategy_id": snap["id"], "strategy_version": snap["version"],
                    "group_id": gid, "group_label": glabel, "condition_id": c.id, "condition_label": c.label or c.id,
                    "condition_type": c.type, "weight": c.weight, "status": st, "satisfaction": sat, "points": point,
                    "missing_code": rcode, "missing_reason": reason})
            recomputed = round(100 * pts / w_eval, 2) if w_eval > 0 else None
            engine_score = s["score"] if s else None
            stored = p["value"]
            same = (stored is None and engine_score is None) or (
                stored is not None and engine_score is not None and abs(stored - engine_score) <= TOL)
            same_formula = (engine_score is None and recomputed is None) or (
                engine_score is not None and recomputed is not None and abs(engine_score - recomputed) <= TOL)
            in_pool = all(evaluable.get((start, ind, code, k)) for k in pc_items) if pc.get("enabled") else None
            out.update({
                "hard_status": s["hard_status"] if s else None,
                "classification": s["classification"] if s else None,
                "classification_stored": p["classification"],
                "score_recomputed": engine_score, "score_from_points": recomputed, "score_stored": stored,
                "score_match": same, "score_formula_match": same_formula,
                "score_coverage": s["score_coverage"] if s else None,
                "conditions_total": len(conds), "conditions_evaluable": n_eval, "conditions_pass": n_pass,
                "conditions_fail": n_fail, "conditions_missing": n_miss,
                "weight_evaluable": round(w_eval, 6), "points_total": round(pts, 6),
                "evaluable_stored": p["evaluable"], "eligible_stored": p["eligible"],
                "exclusion_reason": p["exclusion_reason"],
                "industry_pct_rank": p["industry_pct_rank"], "quintile": p["quintile"],
                "selected": p["selected"], "selected_check": (code in sel_codes) == bool(p["selected"]),
                "in_portfolio_pool": in_pool,
                "in_common_roe_next": p["in_common_roe_next"], "in_common_roa_next": p["in_common_roa_next"],
                "in_common_return": p["in_common_return"],
                "roe_next": p["roe_next"], "roa_next": p["roa_next"], "return_pct": p["return_pct"],
                "return_missing_reason": p["return_missing_reason"], "return_flags": p["return_flags"],
            })
            if not same:
                issues.append(f"{start} {ind} {code}：重新計算 {engine_score} ≠ 實驗保存 {stored}")
            if (s["classification"] if s else None) != p["classification"]:
                issues.append(f"{start} {ind} {code}：分類 {s and s['classification']} ≠ 保存 {p['classification']}")
            wide.append(out)


def write(path: Path, rows: list[dict]):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


write(OUT / f"exp{EXP_ID}_{ITEM}_conditions_wide.csv", wide)
write(OUT / f"exp{EXP_ID}_{ITEM}_conditions_long.csv", long_rows)
write(OUT / f"exp{EXP_ID}_{ITEM}_condition_list.csv",
      [{"group_id": g, "group_label": gl, "condition_id": c.id, "condition_label": c.label or c.id, "type": c.type,
        "weight": c.weight, "missing_policy": c.missing_policy, "note": getattr(c, "note", None) or ""}
       for g, gl, c in conds])

keys = [(r["code"], r["research_industry"], r["period_start"]) for r in wide]
report = {
    "experiment": {"id": EXP_ID, "name": exp_name, "item": ITEM, "strategy": snap["name"],
                   "strategy_id": snap["id"], "version": snap["version"], "soft_mode": soft_mode,
                   "snapshot_vs_current_version": snapshot_vs_current, "definition_sha12": _h(raw_def)},
    "rows_wide": len(wide), "rows_long": len(long_rows), "unique_keys": len(set(keys)),
    "duplicates": len(keys) - len(set(keys)),
    "by_period": Counter(r["period_start"] for r in wide),
    "by_industry": Counter(r["research_industry_name"] for r in wide),
    "companies_unique": len({r["code"] for r in wide}),
    "conditions": len(conds), "groups": len({g for g, _, _ in conds}),
    "score_match": Counter(str(r["score_match"]) for r in wide),
    "score_formula_match": Counter(str(r["score_formula_match"]) for r in wide),
    "score_stored_missing": sum(r["score_stored"] is None for r in wide),
    "classification": Counter(str(r["classification"]) for r in wide),
    "selected": Counter(str(r["selected"]) for r in wide), "selected_check_fail": sum(not r["selected_check"] for r in wide),
    "in_portfolio_pool": Counter(str(r["in_portfolio_pool"]) for r in wide),
    "in_common_return": Counter(str(r["in_common_return"]) for r in wide),
    "missing_targets": {t: sum(r[t] is None for r in wide) for t in ("roe_next", "roa_next", "return_pct")},
    "return_flags_nonempty": sum(bool(r["return_flags"]) for r in wide),
    "condition_status": {cid: {st: n for (c2, st), n in status_counter.items() if c2 == cid} for _, _, c in conds
                         for cid in [c.id]},
    "missing_reasons": [{"condition": c, "code": rc, "reason": rs, "n": n} for (c, rc, rs), n in sorted(miss_counter.items(), key=lambda x: (x[0][0], -x[1]))],
    "issues": issues,
}
(OUT / f"exp{EXP_ID}_{ITEM}_check_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str))
print(json.dumps({k: v for k, v in report.items() if k not in ("missing_reasons", "condition_status")},
                 ensure_ascii=False, indent=1, default=str))
