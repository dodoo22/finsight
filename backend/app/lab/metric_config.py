"""Research settings (研究設定) of every comparable item: indicators, rule strategies and the Piotroski baseline.

Three layers are kept apart:

1. **Objective definition** of an indicator — formula, unit, missing rule — lives in ``app.indicators.registry``.
   Validity limits and references are listed here (``valid_rule``, ``references``) but never change a value.
2. **Default research settings** of an item (this module): the evaluation direction of an indicator
   (``desc`` high first · ``asc`` low first · ``none`` no good/bad direction) and its default **selection spec**
   (see ``MODES``). Every item has its own spec; none of them is claimed to be optimal. ``origin`` tells where a
   default comes from: ``literature`` (a cited paper), ``strategy`` (the strategy's own conditions), ``system``
   (a research default supplied by the system — not an optimised or recommended value) or ``user``.
3. **Experiment settings** (periods, industries, capital, costs, comparison mode …) belong to each experiment.

A researcher's changes are stored as **versions** (``MetricPreferenceVersion``: one row per change, holding every
override). Keys: an indicator key (``roe``), ``strategy:<id>`` for a rule strategy, ``piotroski``. Restoring a
default writes a new version without that key. Experiments keep a snapshot of the settings they used, so later
changes never alter a finished experiment.

Legacy overrides (``{"direction": "desc|asc|range|none", "range": …}``, written before selection specs existed)
are read as: ``range`` → direction ``none`` + selection ``range``; other directions → that direction + the
default selection of that direction.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.indicators.registry import METRICS
from app.models import MetricPreferenceVersion

CONFIG_VERSION = "research-defaults-2026-12-13.2"
DIRECTIONS = {"desc": "高值優先", "asc": "低值優先", "none": "不設定好壞方向",
              "range": "自訂區間"}  # "range" only appears in legacy settings / experiments
METRIC_DIRECTIONS = ("desc", "asc", "none")
MODES = {"full": "符合完整策略條件", "pass": "通過全部必要條件", "threshold": "指定門檻", "top_n": "Top N",
         "top_pct": "Top X%", "range": "符合指定區間", "none": "不選股，僅統計分析"}
ORIGINS = {"literature": "文獻依據", "strategy": "策略定義", "system": "系統提供的研究預設（非最佳化結果）",
           "user": "使用者設定"}
SYSTEM_TOP_PCT = 20.0  # research default of rankable indicators; not derived from any study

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

# key, default direction, valid-value rule, limitations, references
_D = [
    ("roe", "desc", "平均股東權益 > 0（≤ 0 為缺失值）",
     ["高財務槓桿也會推高 ROE；權益為負或極小時不具比較意義。"], ["cfa_fsa", "hxz2015", "mops_fin"]),
    ("roa", "desc", "平均總資產 > 0",
     ["資產密集度不同的產業之間不宜直接比較。"], ["cfa_fsa", "mops_fin"]),
    ("roic", "desc", "平均投入資本（權益＋有息負債－現金）> 0",
     ["不適用金融業（資料集已排除）；現金部位很大的公司投入資本可能 ≤ 0 而成為缺失值。",
      "有效稅率不在 0–50% 時以法定 20% 代入。"], ["cfa_fsa", "damodaran"]),
    ("gross_margin", "desc", "營業收入 > 0",
     ["不同產品組合、代工與自有品牌的毛利率結構差異大，建議在同產業內比較。"],
     ["cfa_fsa", "novymarx2013", "mops_fin"]),
    ("operating_margin", "desc", "營業收入 > 0",
     ["含研發等營業費用；研發投入高的年度營業利益率會下降，不代表經營較差。"], ["cfa_fsa", "ff2015", "mops_fin"]),
    ("revenue_growth", "desc", "基期營收 > 0",
     ["基期很小時成長率可能極端（保留原值，不刪除，於資料品質中標示 |成長率| > 100% 的家數）。",
      "高成長公司後續報酬不一定較佳（文獻中有成長股報酬偏低的發現），此方向僅為候選研究設定。"],
     ["cfa_fsa", "lsv1994"]),
    ("fcf_margin", "desc", "營業收入 > 0；資本支出以正數儲存（FinMind 原始值為負，匯入時轉正）",
     ["資本支出只含取得不動產、廠房及設備，不含無形資產與使用權資產；大額擴產年度 FCF 會偏低。"],
     ["cfa_fsa", "damodaran"]),
    ("ocf_margin", "desc", "營業收入 > 0",
     ["營運資金變動會讓單一年度的營業現金流大幅波動。"], ["cfa_fsa", "sloan1996"]),
    ("pe", "asc", "EPS > 0 才計算（≤ 0 為缺失值，不視為便宜或昂貴）",
     ["虧損公司被排除，排序只在獲利公司間進行。"], ["lsv1994", "mops_fin"]),
    ("pb", "asc", "每股淨值 > 0（股東權益 > 0）",
     ["研發、品牌等未入帳的無形資產會讓 P/B 偏高。"], ["ff1992", "lsv1994"]),
    ("inventory_turnover", "desc", "營業成本 > 0 且平均存貨 > 0（需期初與期末存貨）",
     ["存貨很少的公司週轉率會極高；不同產品保存期限差異大。"], ["cfa_fsa", "tz2002"]),
    ("fixed_asset_turnover", "desc", "平均不動產、廠房及設備淨額 > 0（需期初與期末）",
     ["大額擴產剛完成、尚未量產的年度週轉率會偏低。"], ["cfa_fsa"]),
    ("cash_conversion_cycle", "asc", "存貨、應收帳款、應付帳款皆有期初與期末資料，營業收入與營業成本 > 0",
     ["應收帳款含應收票據，應付帳款不含應付票據（資料來源無此科目）。",
      "CCC 可能為負值（供應商融資），保留原值。"], ["cfa_fsa", "deloof2003"]),
    ("debt_ratio", "none", "總資產 > 0",
     ["沒有普遍適用的最佳負債比率，不預設越高或越低越好；僅做全樣本統計與分組分析。"], ["cfa_fsa", "mops_fin"]),
    ("current_ratio", "none", "流動負債 > 0",
     ["流動比率過高可能代表資金閒置，不預設越高越好。"], ["cfa_fsa", "mops_fin"]),
    ("capex_to_revenue", "none", "營業收入 > 0",
     ["資本支出高可能是擴產投資也可能是過度投資，不預設方向。"], ["twx2004", "damodaran"]),
]
UNSUPPORTED = {
    "rd_ratio": {"key": "rd_ratio", "name": "研發費用率", "category": "經營效率", "unit": "percent",
                 "formula": "研發費用 ÷ 營業收入 × 100%", "direction": "none",
                 "valid_rule": "營業收入 > 0", "references": ["cls2001", "cfa_fsa"],
                 "limitations": ["研發投入多寡本身不代表好壞，不預設方向。"],
                 "data_status": "unsupported",
                 "unsupported_reason": "FinMind 綜合損益表只提供「營業費用」合計，沒有獨立的研發費用科目；"
                                       "不以營業費用代替，暫不計算。"},
}


# ------------------------------------------------------------------ selection specs
def legal_modes(kind: str, direction: str | None = None, data_status: str = "supported") -> list[str]:
    """Selection modes that make sense for an item. kind: rules | piotroski | metric."""
    if data_status != "supported":
        return ["none"]
    if kind == "rules":
        return ["full", "pass", "threshold", "top_n", "top_pct", "none"]
    if kind == "piotroski":
        return ["threshold", "top_n", "top_pct", "none"]
    if direction in ("desc", "asc"):
        return ["top_n", "top_pct", "threshold", "range", "none"]
    return ["range", "none"]  # no good/bad direction: an explicit range can still screen, nothing can be ranked


def default_selection(kind: str, direction: str | None = None, data_status: str = "supported") -> dict:
    if data_status != "supported":
        return {"mode": "none", "origin": "system", "basis": "資料尚未支援"}
    if kind == "rules":
        return {"mode": "full", "require_complete": False, "origin": "strategy",
                "basis": "依策略本身的條件：硬性條件全部通過且軟性條件全部符合"}
    if kind == "piotroski":
        return {"mode": "threshold", "threshold": 8, "origin": "literature", "reference": "piotroski2000",
                "basis": "Piotroski (2000) 以 F-Score 8–9 分為高分組"}
    if direction in ("desc", "asc"):
        return {"mode": "top_pct", "top_pct": SYSTEM_TOP_PCT, "origin": "system",
                "basis": "系統提供的研究預設比例，沒有文獻或策略依據，不代表最佳設定"}
    return {"mode": "none", "origin": "system", "basis": "未設定好壞方向：只做全樣本統計與分組分析"}


def validate_selection(kind: str, direction: str | None, sel: dict, data_status: str = "supported") -> dict:
    """Normalised selection spec, or ValueError with a message the researcher can act on."""
    mode = (sel or {}).get("mode")
    if mode not in legal_modes(kind, direction, data_status):
        allowed = "、".join(MODES[m] for m in legal_modes(kind, direction, data_status))
        raise ValueError(f"此項目不適用「{MODES.get(mode, mode)}」，可用：{allowed}")
    out: dict = {"mode": mode, "origin": sel.get("origin") or "user", "note": str(sel.get("note") or "")[:300]}
    for k in ("basis", "reference"):
        if sel.get(k):
            out[k] = str(sel[k])[:300]
    if mode == "top_n":
        n = sel.get("top_n")
        if not isinstance(n, (int, float)) or not 1 <= int(n) <= 500:
            raise ValueError("Top N 需為 1–500 的整數")
        out["top_n"] = int(n)
    if mode == "top_pct":
        x = sel.get("top_pct")
        if not isinstance(x, (int, float)) or not 0 < float(x) <= 100:
            raise ValueError("Top X% 需介於 0（不含）與 100 之間")
        out["top_pct"] = float(x)
    if mode == "threshold":
        t = sel.get("threshold")
        if not isinstance(t, (int, float)):
            raise ValueError("指定門檻需填寫數值")
        lim = {"rules": (0, 100), "piotroski": (0, 9)}.get(kind)
        if lim and not lim[0] <= float(t) <= lim[1]:
            raise ValueError(f"門檻需介於 {lim[0]}–{lim[1]}")
        out["threshold"] = float(t)
    if mode == "range":
        r = sel.get("range")
        if not r or len(r) != 2 or r[0] is None or r[1] is None or float(r[0]) >= float(r[1]):
            raise ValueError("區間需同時設定下限與上限，且下限 < 上限")
        out["range"] = [float(r[0]), float(r[1])]
    if kind == "rules":
        out["require_complete"] = bool(sel.get("require_complete"))
    return out


def describe_selection(kind: str, direction: str | None, sel: dict) -> str:
    m = sel.get("mode")
    order = {"rules": "評分由高至低", "piotroski": "F-Score 由高至低"}.get(kind) or \
        {"desc": "由高至低", "asc": "由低至高"}.get(direction or "", "")
    pool = "通過硬性條件且" if kind == "rules" else ""
    if m == "full":
        t = "完全符合策略所有條件"
    elif m == "pass":
        t = "通過全部硬性（必要）條件"
    elif m == "threshold":
        v = f"{sel['threshold']:g}"
        t = (f"{pool}評分 ≥ {v}" if kind == "rules" else f"F-Score ≥ {v}（九項訊號皆有資料）" if kind == "piotroski"
             else f"指標值 {'≥' if direction == 'desc' else '≤'} {v}")
    elif m == "top_n":
        t = f"{pool}{order}前 {sel['top_n']} 名"
    elif m == "top_pct":
        t = f"{pool}{order}前 {sel['top_pct']:g}%（家數＝⌈X% × 母體⌉，至少 1 家）"
    elif m == "range":
        t = f"{sel['range'][0]:g} ≤ 指標值 ≤ {sel['range'][1]:g} 的企業全部入選"
    else:
        t = "不選股，只做全樣本統計與分組分析"
    if kind == "rules" and sel.get("require_complete"):
        t += "；僅納入所有條件皆可評估的企業"
    return t


def unified_override(kind: str, direction: str | None, sel: dict, unified: dict) -> tuple[dict | None, str]:
    """Mode B: the experiment's Top N / Top X % replaces the item's own cut-off where that is legitimate.

    Returns (spec used or None when the item cannot take part, note). Required conditions, validity limits and an
    explicit range are kept: only the number selected changes."""
    m = sel.get("mode")
    take = {"mode": unified["mode"], "origin": "experiment"}
    take[unified["mode"]] = unified[unified["mode"]]
    if m == "none":
        return None, "預設設定為不選股，不參與投資組合"
    if kind == "metric" and direction not in ("desc", "asc"):
        return None, ("區間內沒有定義排序方法，不能套用 Top N／Top X%" if m == "range"
                      else "沒有排序方向，不參與投資組合")
    if kind == "rules":
        take["require_complete"] = bool(sel.get("require_complete"))
        note = "改為通過硬性條件後依評分取統一家數（硬性條件照舊）"
    elif kind == "piotroski":
        note = "改為九項訊號齊全者依 F-Score 取統一家數"
    else:
        note = "改為有效值依方向排序後取統一家數"
    if m == "range":
        take["range"] = list(sel["range"])
        note = "保留區間條件，區間內依方向排序後取統一家數"
    if m == unified["mode"] and sel.get(m) == unified[unified["mode"]]:
        return take, "與預設相同"
    return take, note


# ------------------------------------------------------------------ indicator defaults
def defaults() -> dict[str, dict]:
    out = {}
    for key, direction, valid, lim, refs in _D:
        m = METRICS[key]
        out[key] = {"key": key, "name": m.name, "category": m.category, "unit": m.unit, "formula": m.formula,
                    "missing_rule": m.missing_rule, "direction": direction, "range": None,
                    "valid_rule": valid, "limitations": lim, "references": refs,
                    "data_status": "supported", "frequencies": list(m.frequencies)}
    for k, v in UNSUPPORTED.items():
        out[k] = {**v, "range": None, "missing_rule": "資料尚未支援", "frequencies": []}
    for v in out.values():
        v["selection"] = default_selection("metric", v["direction"], v["data_status"])
    return out


def _normalise(kind: str, entry: dict, default_dir: str | None = None) -> tuple[str | None, dict | None]:
    """(direction, selection) of a stored override, legacy formats included."""
    d = entry.get("direction", default_dir)
    sel = entry.get("selection")
    if kind == "metric" and d == "range":  # legacy: range was a direction
        return "none", {"mode": "range", "range": entry.get("range"), "origin": "user", "note": entry.get("note") or ""}
    if sel is None:
        sel = default_selection(kind, d)
    return d, sel


def _latest(session: Session) -> MetricPreferenceVersion | None:
    return session.scalars(select(MetricPreferenceVersion).order_by(MetricPreferenceVersion.version.desc())).first()


def effective(session: Session | None = None, overrides: dict | None = None) -> dict[str, dict]:
    """Indicator defaults merged with the researcher's latest saved settings (or the given overrides)."""
    if overrides is None:
        row = _latest(session) if session is not None else None
        overrides = dict(row.overrides) if row else {}
    out = defaults()
    for k, v in out.items():
        v["default_direction"], v["default_selection"] = v["direction"], v["selection"]
        o = overrides.get(k)
        if o and v["data_status"] == "supported":
            d, sel = _normalise("metric", o, v["direction"])
            v.update(direction=d, selection=sel, custom=True, custom_note=o.get("note") or "")
            v["range"] = sel.get("range") if sel.get("mode") == "range" else None
        v["rankable"] = v["data_status"] == "supported" and v["direction"] in ("desc", "asc")
        v["direction_label"] = DIRECTIONS[v["direction"]]
        v["selection_label"] = describe_selection("metric", v["direction"], v["selection"])
        v["default_selection_label"] = describe_selection("metric", v["default_direction"], v["default_selection"])
        v["modes"] = legal_modes("metric", v["direction"], v["data_status"])
        v.setdefault("custom", False)
    return out


def item_setting(overrides: dict, key: str, kind: str) -> dict:
    """Effective settings of a rule strategy (key ``strategy:<id>``) or the Piotroski baseline (``piotroski``)."""
    dflt = default_selection(kind)
    o = overrides.get(key)
    sel = _normalise(kind, o)[1] if o else dflt
    return {"key": key, "kind": kind, "direction": "desc", "selection": sel, "default_selection": dflt,
            "selection_label": describe_selection(kind, "desc", sel),
            "default_selection_label": describe_selection(kind, "desc", dflt), "modes": legal_modes(kind),
            "custom": bool(o), "custom_note": (o or {}).get("note") or ""}


def overrides_of(session: Session) -> dict:
    row = _latest(session)
    return dict(row.overrides) if row else {}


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


def _write(session: Session, ov: dict, msg: str) -> dict:
    cur = preference_state(session)
    session.add(MetricPreferenceVersion(version=cur["version"] + 1, overrides=ov, note=msg))
    session.commit()
    return preference_state(session)


def save_setting(session: Session, key: str, direction: str | None = None, selection: dict | None = None,
                 note: str = "", reset: bool = False) -> dict:
    """Save the default research settings of one item as a new version. reset=True restores the default.

    key: indicator key, ``strategy:<id>`` or ``piotroski``."""
    ov = dict(preference_state(session)["overrides"])
    if reset:
        ov.pop(key, None)
        return _write(session, ov, f"{key} 恢復預設")
    if key == "piotroski" or key.startswith("strategy:"):
        kind, direction = ("piotroski" if key == "piotroski" else "rules"), "desc"
    else:
        d = defaults()
        if key not in d:
            raise ValueError(f"不在研究設定中：{key}")
        if d[key]["data_status"] != "supported":
            raise ValueError(f"{d[key]['name']}：資料尚未支援，無法設定")
        kind = "metric"
        direction = direction or d[key]["direction"]
        if direction not in METRIC_DIRECTIONS:
            raise ValueError("評估方向需為高值優先（desc）、低值優先（asc）或不設定好壞方向（none）")
    sel = validate_selection(kind, direction, {**(selection or default_selection(kind, direction)), "origin": "user"})
    entry = {"selection": sel, "note": note}
    if kind == "metric":
        entry["direction"] = direction
    ov[key] = entry
    return _write(session, ov, f"{key} → {direction if kind == 'metric' else ''} {sel['mode']}".replace("  ", " "))


def save_preference(session: Session, key: str, direction: str | None, rng=None, note: str = "") -> dict:
    """Legacy API (direction desc / asc / range / none). direction None restores the default."""
    if direction is None:
        return save_setting(session, key, reset=True)
    v = validate_override(key, direction, rng)
    if v["direction"] == "range":
        return save_setting(session, key, "none", {"mode": "range", "range": v["range"]}, note)
    return save_setting(session, key, v["direction"], None, note)


def history(session: Session) -> list[dict]:
    rows = session.scalars(select(MetricPreferenceVersion).order_by(MetricPreferenceVersion.version.desc())).all()
    return [{"version": r.version, "note": r.note, "created_at": r.created_at.isoformat(), "overrides": r.overrides}
            for r in rows]


def snapshot(session: Session) -> dict:
    """What an experiment records: defaults version, settings version and the effective indicator settings
    (strategy / Piotroski settings are recorded per item, with the spec actually used)."""
    st = preference_state(session)
    eff = effective(overrides=st["overrides"])
    return {"config_version": CONFIG_VERSION, "preference_version": st["version"], "overrides": st["overrides"],
            "metrics": {k: {f: v[f] for f in ("name", "formula", "unit", "direction", "range", "valid_rule",
                                              "data_status", "custom", "selection", "default_selection")}
                        for k, v in eff.items()}}
