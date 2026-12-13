"""Indicator research settings (指標研究設定): direction, validity, applicable industries and references.

Separation of concerns
----------------------
* The **formula** of every indicator lives in ``app.indicators.registry`` (objective, shared by the whole app).
* This module holds the **research defaults**: the direction used when ranking (desc / asc / range / none),
  which industries it is a candidate for, validity limits and references. These are *candidate research
  settings*, not findings — no direction here is claimed to improve returns.
* A researcher's own changes are stored as **preference versions** (``MetricPreferenceVersion``); every change
  writes a new version, and experiments keep a snapshot of the settings they used, so changing a default later
  never alters a finished experiment.

Directions
----------
``desc`` high → low · ``asc`` low → high · ``range`` inside [lo, hi] (both bounds required; every company in
the range is selected, no top-N cut) · ``none`` no default direction: used only for full-sample statistics and
group analysis, never for portfolio selection.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.indicators.registry import METRICS
from app.models import MetricPreferenceVersion

CONFIG_VERSION = "metric-defaults-2026-12-13.1"
DIRECTIONS = {"desc": "由高至低", "asc": "由低至高", "range": "自訂區間", "none": "不預設方向"}
ALL = "all"

# References. Academic entries are cited as related literature on the measure only (no URL is given where it was
# not verified); none of them is claimed to show that the measure selects better stocks in these industries.
SOURCES = {
    "cfa_fsa": {"title": "CFA Institute, International Financial Statement Analysis (Robinson, Henry, Pirie & Broihahn), "
                         "財務比率分析章節（獲利能力、經營效率、流動性、償債能力比率之定義）", "url": None, "type": "教材"},
    "mops_fin": {"title": "公開資訊觀測站「財務比較 E 點通」（上市櫃公司財務比率與同業比較）",
                 "url": "https://mopsfin.twse.com.tw/", "type": "官方資料"},
    "damodaran": {"title": "Damodaran Online：各產業財務資料（獲利率、資本支出、營運資金等）",
                  "url": "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html", "type": "產業資料"},
    "piotroski2000": {"title": "Piotroski, J. D. (2000). Value investing: The use of historical financial statement "
                               "information to separate winners from losers. Journal of Accounting Research, 38 (Supplement), 1–41.",
                      "url": None, "type": "學術論文"},
    "novymarx2013": {"title": "Novy-Marx, R. (2013). The other side of value: The gross profitability premium. "
                              "Journal of Financial Economics, 108(1), 1–28.", "url": None, "type": "學術論文"},
    "ff2015": {"title": "Fama, E. F., & French, K. R. (2015). A five-factor asset pricing model. "
                        "Journal of Financial Economics, 116(1), 1–22.", "url": None, "type": "學術論文"},
    "hxz2015": {"title": "Hou, K., Xue, C., & Zhang, L. (2015). Digesting anomalies: An investment approach. "
                         "Review of Financial Studies, 28(3), 650–705.", "url": None, "type": "學術論文"},
    "ff1992": {"title": "Fama, E. F., & French, K. R. (1992). The cross-section of expected stock returns. "
                        "Journal of Finance, 47(2), 427–465.", "url": None, "type": "學術論文"},
    "lsv1994": {"title": "Lakonishok, J., Shleifer, A., & Vishny, R. W. (1994). Contrarian investment, extrapolation, "
                         "and risk. Journal of Finance, 49(5), 1541–1578.", "url": None, "type": "學術論文"},
    "twx2004": {"title": "Titman, S., Wei, K. C. J., & Xie, F. (2004). Capital investments and stock returns. "
                         "Journal of Financial and Quantitative Analysis, 39(4), 677–700.", "url": None, "type": "學術論文"},
    "cls2001": {"title": "Chan, L. K. C., Lakonishok, J., & Sougiannis, T. (2001). The stock market valuation of research "
                         "and development expenditures. Journal of Finance, 56(6), 2431–2456.", "url": None, "type": "學術論文"},
    "sloan1996": {"title": "Sloan, R. G. (1996). Do stock prices fully reflect information in accruals and cash flows about "
                           "future earnings? The Accounting Review, 71(3), 289–315.", "url": None, "type": "學術論文"},
    "deloof2003": {"title": "Deloof, M. (2003). Does working capital management affect profitability of Belgian firms? "
                            "Journal of Business Finance & Accounting, 30(3–4), 573–588.", "url": None, "type": "學術論文"},
    "tz2002": {"title": "Thomas, J. K., & Zhang, H. (2002). Inventory changes and future returns. "
                        "Review of Accounting Studies, 7(2–3), 163–187.", "url": None, "type": "學術論文"},
}

# key, default direction, applicable research industries, rankable, valid-value rule, limitations, references
_D = [
    ("roe", "desc", ALL, "平均股東權益 > 0（≤ 0 為缺失值）",
     ["高財務槓桿也會推高 ROE；權益為負或極小時不具比較意義。"], ["cfa_fsa", "hxz2015", "mops_fin"]),
    ("roa", "desc", ALL, "平均總資產 > 0",
     ["資產密集度不同的產業之間不宜直接比較。"], ["cfa_fsa", "mops_fin"]),
    ("roic", "desc", ["semi_mfg", "ic_design", "food"], "平均投入資本（權益＋有息負債－現金）> 0",
     ["不適用金融業（資料集已排除）；現金部位很大的公司投入資本可能 ≤ 0 而成為缺失值。",
      "有效稅率不在 0–50% 時以法定 20% 代入。"], ["cfa_fsa", "damodaran"]),
    ("gross_margin", "desc", ["semi_mfg", "ic_design", "food"], "營業收入 > 0",
     ["不同產品組合、代工與自有品牌的毛利率結構差異大，建議在同產業內比較。"],
     ["cfa_fsa", "novymarx2013", "mops_fin"]),
    ("operating_margin", "desc", ["ic_design"], "營業收入 > 0",
     ["含研發等營業費用；研發投入高的年度營業利益率會下降，不代表經營較差。"], ["cfa_fsa", "ff2015", "mops_fin"]),
    ("revenue_growth", "desc", ["ic_design"], "基期營收 > 0",
     ["基期很小時成長率可能極端（保留原值，不刪除，於資料品質中標示 |成長率| > 100% 的家數）。",
      "高成長公司後續報酬不一定較佳（文獻中有成長股報酬偏低的發現），此方向僅為候選研究設定。"],
     ["cfa_fsa", "lsv1994"]),
    ("fcf_margin", "desc", ["semi_mfg"], "營業收入 > 0；資本支出以正數儲存（FinMind 原始值為負，匯入時轉正）",
     ["資本支出只含取得不動產、廠房及設備，不含無形資產與使用權資產；大額擴產年度 FCF 會偏低。"],
     ["cfa_fsa", "damodaran"]),
    ("ocf_margin", "desc", ["food"], "營業收入 > 0",
     ["營運資金變動會讓單一年度的營業現金流大幅波動。"], ["cfa_fsa", "sloan1996"]),
    ("pe", "asc", ALL, "EPS > 0 才計算（≤ 0 為缺失值，不視為便宜或昂貴）",
     ["虧損公司被排除，排序只在獲利公司間進行。"], ["lsv1994", "mops_fin"]),
    ("pb", "asc", ALL, "每股淨值 > 0（股東權益 > 0）",
     ["研發、品牌等未入帳的無形資產會讓 P/B 偏高。"], ["ff1992", "lsv1994"]),
    ("inventory_turnover", "desc", ["food"], "營業成本 > 0 且平均存貨 > 0（需期初與期末存貨）",
     ["存貨很少的公司週轉率會極高；不同產品保存期限差異大。"], ["cfa_fsa", "tz2002"]),
    ("fixed_asset_turnover", "desc", ["semi_mfg"], "平均不動產、廠房及設備淨額 > 0（需期初與期末）",
     ["大額擴產剛完成、尚未量產的年度週轉率會偏低。"], ["cfa_fsa"]),
    ("cash_conversion_cycle", "asc", ["food"], "存貨、應收帳款、應付帳款皆有期初與期末資料，營業收入與營業成本 > 0",
     ["只作為食品工業的候選研究設定；應收帳款含應收票據，應付帳款不含應付票據（資料來源無此科目）。",
      "CCC 可能為負值（供應商融資），保留原值。"], ["cfa_fsa", "deloof2003"]),
    ("debt_ratio", "none", ALL, "總資產 > 0",
     ["沒有普遍適用的最佳負債比率，不預設越高或越低越好；僅做全樣本統計與分組分析。"], ["cfa_fsa", "mops_fin"]),
    ("current_ratio", "none", ALL, "流動負債 > 0",
     ["流動比率過高可能代表資金閒置，不預設越高越好。"], ["cfa_fsa", "mops_fin"]),
    ("capex_to_revenue", "none", ["semi_mfg"], "營業收入 > 0",
     ["資本支出高可能是擴產投資也可能是過度投資，不預設方向。"], ["twx2004", "damodaran"]),
]
UNSUPPORTED = {
    "rd_ratio": {"key": "rd_ratio", "name": "研發費用率", "category": "經營效率", "unit": "percent",
                 "formula": "研發費用 ÷ 營業收入 × 100%", "direction": "none", "industries": ["ic_design"],
                 "valid_rule": "營業收入 > 0", "references": ["cls2001", "cfa_fsa"],
                 "limitations": ["研發投入多寡本身不代表好壞，不預設方向。"],
                 "data_status": "unsupported",
                 "unsupported_reason": "FinMind 綜合損益表只提供「營業費用」合計，沒有獨立的研發費用科目；"
                                       "不以營業費用代替，暫不計算。"},
}

# candidate indicators per research industry (common baselines are added separately)
INDUSTRY_METRICS = {
    "semi_mfg": ["gross_margin", "fcf_margin", "capex_to_revenue", "fixed_asset_turnover"],
    "ic_design": ["rd_ratio", "gross_margin", "operating_margin", "revenue_growth"],
    "food": ["ocf_margin", "gross_margin", "inventory_turnover", "cash_conversion_cycle"],
}
COMMON_METRICS = ["roe", "roa", "roic"]


def defaults() -> dict[str, dict]:
    out = {}
    for key, direction, industries, valid, lim, refs in _D:
        m = METRICS[key]
        out[key] = {"key": key, "name": m.name, "category": m.category, "unit": m.unit, "formula": m.formula,
                    "missing_rule": m.missing_rule, "direction": direction, "range": None,
                    "industries": industries, "valid_rule": valid, "limitations": lim, "references": refs,
                    "data_status": "supported", "frequencies": list(m.frequencies)}
    for k, v in UNSUPPORTED.items():
        out[k] = {**v, "range": None, "missing_rule": "資料尚未支援", "frequencies": []}
    return out


def _latest(session: Session) -> MetricPreferenceVersion | None:
    return session.scalars(select(MetricPreferenceVersion).order_by(MetricPreferenceVersion.version.desc())).first()


def effective(session: Session | None = None, overrides: dict | None = None) -> dict[str, dict]:
    """Defaults merged with the researcher's latest saved preferences (or the given overrides)."""
    if overrides is None:
        row = _latest(session) if session is not None else None
        overrides = dict(row.overrides) if row else {}
    out = defaults()
    for k, o in overrides.items():
        if k in out and out[k]["data_status"] == "supported":
            out[k] = {**out[k], "direction": o["direction"], "range": o.get("range"), "custom": True,
                      "custom_note": o.get("note") or ""}
    for k, v in out.items():
        v["rankable"] = v["data_status"] == "supported" and v["direction"] in ("desc", "asc", "range")
        v["direction_label"] = DIRECTIONS[v["direction"]]
        v.setdefault("custom", False)
    return out


def preference_state(session: Session) -> dict:
    row = _latest(session)
    return {"version": row.version if row else 0, "overrides": dict(row.overrides) if row else {},
            "created_at": row.created_at.isoformat() if row else None, "note": row.note if row else ""}


def validate_override(key: str, direction: str, rng) -> dict:
    d = defaults()
    if key not in d:
        raise ValueError(f"不在指標研究設定中：{key}")
    if d[key]["data_status"] != "supported":
        raise ValueError(f"{d[key]['name']}：資料尚未支援，無法設定")
    if direction not in DIRECTIONS:
        raise ValueError("方向需為 desc、asc、range 或 none")
    if direction == "range":
        if not rng or len(rng) != 2 or rng[0] is None or rng[1] is None or rng[0] >= rng[1]:
            raise ValueError("區間需同時設定下限與上限，且下限 < 上限")
        return {"direction": direction, "range": [float(rng[0]), float(rng[1])]}
    return {"direction": direction, "range": None}


def save_preference(session: Session, key: str, direction: str | None, rng=None, note: str = "") -> dict:
    """Write a new preference version. direction None = restore the default for `key`."""
    cur = preference_state(session)
    ov = dict(cur["overrides"])
    if direction is None:
        ov.pop(key, None)
        msg = f"{key} 恢復預設"
    else:
        ov[key] = {**validate_override(key, direction, rng), "note": note}
        msg = f"{key} → {direction}"
    row = MetricPreferenceVersion(version=cur["version"] + 1, overrides=ov, note=msg)
    session.add(row)
    session.commit()
    return preference_state(session)


def history(session: Session) -> list[dict]:
    rows = session.scalars(select(MetricPreferenceVersion).order_by(MetricPreferenceVersion.version.desc())).all()
    return [{"version": r.version, "note": r.note, "created_at": r.created_at.isoformat(), "overrides": r.overrides}
            for r in rows]


def snapshot(session: Session) -> dict:
    """What an experiment records: defaults version, preference version and the effective settings."""
    st = preference_state(session)
    eff = effective(overrides=st["overrides"])
    return {"config_version": CONFIG_VERSION, "preference_version": st["version"], "overrides": st["overrides"],
            "metrics": {k: {f: v[f] for f in ("name", "formula", "unit", "direction", "range", "valid_rule",
                                              "data_status", "custom")} for k, v in eff.items()}}
