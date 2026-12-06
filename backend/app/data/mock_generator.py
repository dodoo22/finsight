"""Simulated (mock) Taiwanese-style financial dataset.

!!! 這是模擬資料，不是任何真實企業的財務數據。 !!!

* Company codes use an ``S`` prefix (e.g. ``S2301``), which is never a valid TWSE/TPEx code, and
  every row carries ``is_simulated=True`` / ``data_source="simulated"`` so the UI can label it.
* Company names are fictional. Any resemblance to a real company is coincidental.
* Values are generated from "archetypes" (steady grower, leveraged ROE, one-off gain ...) so that
  the rule engine has realistic, diverse cases to work on, including deliberately missing values.

Units follow MOPS conventions: amounts in thousand NTD, shares in thousand shares, per-share in NTD.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np

ANNUAL_YEARS = list(range(2019, 2026))  # FY2019 .. FY2025 (FY2025 annual report published 2026-03)
QUARTERS = [(2024, q) for q in range(1, 5)] + [(2025, q) for q in range(1, 5)] + [(2026, q) for q in range(1, 4)]
SEASONALITY = np.array([0.23, 0.245, 0.26, 0.265])


@dataclass
class IndustryProfile:
    name: str
    gross_margin: float  # %
    opex_ratio: float  # % of revenue
    asset_turnover: float
    debt_ratio: float
    capex_intensity: float  # capex / revenue
    pe: float
    dso: float
    dio: float
    names: list[str] = field(default_factory=list)


INDUSTRIES: list[IndustryProfile] = [
    IndustryProfile("半導體業", 45, 14, 0.55, 0.32, 0.28, 20, 55, 70,
                    ["晶耀科技", "矽泓半導體", "微辰電子", "辰芯科技", "宇晶微系統", "碩微半導體", "朗矽科技", "皓晶電子"]),
    IndustryProfile("電子零組件業", 24, 11, 0.85, 0.45, 0.07, 14, 75, 60,
                    ["聯鈞精密", "泓碩電子", "昱展科技", "鼎岳零組件", "沛宏電子", "晟研精工", "嘉頡科技"]),
    IndustryProfile("電腦及週邊設備業", 12, 6, 1.6, 0.58, 0.02, 12, 80, 45,
                    ["翔麟電腦", "雲碩資訊", "博匯科技", "晉宇電通", "遠璟數位", "崇翊系統"]),
    IndustryProfile("食品工業", 28, 18, 1.1, 0.42, 0.04, 17, 35, 50,
                    ["禾豐食品", "穗香實業", "麥田食品", "鮮盈企業", "鈺穀食品", "膳采生技"]),
    IndustryProfile("鋼鐵工業", 11, 4, 0.75, 0.5, 0.05, 11, 50, 90,
                    ["鋼毅實業", "冶勝鋼鐵", "鑫錚金屬", "恆鍛工業", "立鈦鋼材", "堅泰鋼鐵"]),
    IndustryProfile("航運業", 20, 6, 0.55, 0.52, 0.12, 8, 30, 10,
                    ["海翔航運", "遠渡海運", "東擎船務", "瀚洋航運", "星泊運輸", "長澄海運"]),
    IndustryProfile("生技醫療業", 52, 32, 0.5, 0.3, 0.06, 30, 70, 120,
                    ["康鉑生技", "安澤醫療", "瑞晞生醫", "合沛藥業", "益晨生技", "賦康醫材", "諾采生醫"]),
    IndustryProfile("塑膠工業", 16, 6, 0.8, 0.4, 0.05, 13, 55, 60,
                    ["聚丞化學", "翔塑工業", "宏聚材料", "台駿塑膠", "瑋勝化工"]),
    IndustryProfile("建材營造業", 22, 7, 0.4, 0.62, 0.01, 9, 40, 400,
                    ["築遠建設", "鴻築營造", "瑞居開發", "達磊建設", "城宇營造", "安麓建設"]),
    IndustryProfile("貿易百貨業", 30, 22, 1.3, 0.5, 0.03, 18, 15, 45,
                    ["悅匯百貨", "樂采貿易", "全昇商行", "恆佳零售", "優品通路", "尚品百貨"]),
]

ARCHETYPES = [
    "steady_grower",
    "high_growth",
    "cyclical",
    "leveraged_roe",
    "value_dividend",
    "declining",
    "one_off_gain",
    "loss_maker",
    "cash_poor",
    "average",
]

ARCHETYPE_LABELS = {
    "steady_grower": "穩定成長型",
    "high_growth": "高成長型",
    "cyclical": "景氣循環型",
    "leveraged_roe": "高槓桿型",
    "value_dividend": "高股息價值型",
    "declining": "營運衰退型",
    "one_off_gain": "業外收益型",
    "loss_maker": "虧損轉機型",
    "cash_poor": "現金轉換偏弱型",
    "average": "一般型",
}


@dataclass
class MockCompany:
    code: str
    name: str
    industry: str
    market: str
    archetype: str
    description: str
    annual: list[dict]
    quarterly: list[dict]


def _growth_path(arch: str, rng: np.random.Generator, n: int) -> np.ndarray:
    if arch == "steady_grower":
        return rng.uniform(0.07, 0.15, n)
    if arch == "high_growth":
        return rng.uniform(0.18, 0.40, n)
    if arch == "cyclical":
        phase = rng.uniform(0, 2 * np.pi)
        return 0.05 + 0.28 * np.sin(np.arange(n) * 1.25 + phase) + rng.normal(0, 0.04, n)
    if arch == "declining":
        return rng.uniform(-0.12, -0.01, n)
    if arch == "value_dividend":
        return rng.uniform(-0.02, 0.06, n)
    if arch == "loss_maker":
        return rng.uniform(-0.15, 0.2, n)
    return rng.normal(0.06, 0.08, n)


def _r(x: float | None, nd: int = 0) -> float | None:
    if x is None:
        return None
    return float(round(x, nd))


def _generate_company(code: str, name: str, ind: IndustryProfile, arch: str, market: str,
                      rng: np.random.Generator) -> MockCompany:
    n = len(ANNUAL_YEARS)
    growth = _growth_path(arch, rng, n + 1)
    revenue0 = float(rng.uniform(1.5e6, 1.2e8))  # 15 億 ~ 1,200 億元 (千元)

    gm_base = ind.gross_margin + rng.normal(0, ind.gross_margin * 0.15)
    opex = ind.opex_ratio + rng.normal(0, ind.opex_ratio * 0.1)
    debt_ratio_target = float(np.clip(ind.debt_ratio + rng.normal(0, 0.06), 0.12, 0.85))
    if arch == "leveraged_roe":
        debt_ratio_target = float(rng.uniform(0.72, 0.84))
    if arch in ("steady_grower", "value_dividend"):
        debt_ratio_target = float(np.clip(debt_ratio_target - 0.08, 0.12, 0.7))

    ocf_ratio = rng.uniform(1.0, 1.45)
    if arch == "cash_poor":
        ocf_ratio = rng.uniform(0.15, 0.55)
    payout = rng.uniform(0.35, 0.6) if arch != "value_dividend" else rng.uniform(0.75, 0.95)
    capex_int = ind.capex_intensity * rng.uniform(0.6, 1.4) * (1.8 if arch == "high_growth" else 1.0)
    pe_target = ind.pe * rng.uniform(0.75, 1.3)
    if arch == "high_growth":
        pe_target *= 1.6
    if arch == "value_dividend":
        pe_target *= 0.65
    shares = float(rng.uniform(1.5e5, 2.5e6))  # 千股
    tax_rate = float(rng.uniform(0.16, 0.22))
    ibd_share = float(rng.uniform(0.3, 0.6))
    cash_ratio = float(rng.uniform(0.08, 0.22))

    annual: list[dict] = []
    rev = revenue0
    equity: float | None = None
    for i, year in enumerate(ANNUAL_YEARS):
        if i > 0:
            rev = rev * (1 + growth[i])
        gm = gm_base + rng.normal(0, 1.2)
        if arch == "declining":
            gm = gm_base - 1.6 * i + rng.normal(0, 0.4)
        if arch == "high_growth":
            gm = gm_base + 0.8 * i + rng.normal(0, 0.5)
        if arch == "cyclical":
            gm = gm_base + 90 * growth[i] * 0.12 + rng.normal(0, 1)
        opm = gm - opex + rng.normal(0, 0.6)
        if arch == "leveraged_roe":
            opm = max(opm, 4.0)
        if arch == "loss_maker" and i in (2, 3, 4):
            opm = -abs(opm) * rng.uniform(0.3, 1.0) - 2
        gross_profit = rev * gm / 100
        operating_income = rev * opm / 100

        non_op = operating_income * rng.normal(0.04, 0.05)
        if arch == "one_off_gain" and year >= 2024:
            # one-off disposal gain dominates pre-tax profit in the latest years
            non_op = abs(operating_income) * rng.uniform(1.3, 2.5) + rev * 0.02

        if equity is None:
            # initialise equity so that ROE starts near a plausible level
            ta0 = rev / ind.asset_turnover
            equity = ta0 * (1 - debt_ratio_target)
        dr = float(np.clip(debt_ratio_target + rng.normal(0, 0.015), 0.08, 0.9))
        total_assets = equity / (1 - dr)
        total_liabilities = total_assets - equity
        ibd = total_liabilities * ibd_share
        interest = ibd * rng.uniform(0.015, 0.03)

        pretax = operating_income + non_op - interest
        tax = max(pretax * tax_rate, 0.0) if pretax > 0 else 0.0
        net_income = pretax - tax
        eps = net_income / shares

        cogs = rev - gross_profit
        ar = rev * (ind.dso * rng.uniform(0.85, 1.15) * (1.6 if arch == "cash_poor" else 1.0)) / 365
        inv = cogs * (ind.dio * rng.uniform(0.85, 1.15)) / 365
        cash = total_assets * cash_ratio
        current_assets = min((ar + inv + cash) * 1.12, total_assets * 0.92)
        current_ratio = rng.uniform(1.2, 2.4) if arch not in ("leveraged_roe", "declining") else rng.uniform(0.75, 1.25)
        current_liabilities = min(current_assets / current_ratio, total_liabilities * 0.95)

        ocf = net_income * ocf_ratio + rng.normal(0, abs(net_income) * 0.1) if net_income > 0 else net_income * 0.5 + rev * 0.01
        if arch == "one_off_gain" and year >= 2024:
            ocf = (operating_income * (1 - tax_rate)) * ocf_ratio  # gain is non-cash / investing
        capex = rev * capex_int * rng.uniform(0.8, 1.2)
        dividends = max(net_income, 0) * payout
        investing = -capex * rng.uniform(1.0, 1.2)
        financing = -dividends + rng.normal(0, rev * 0.02)

        if eps > 0:
            price = eps * pe_target * rng.uniform(0.85, 1.15)
        else:
            price = (equity / shares) * rng.uniform(0.8, 1.4)
        dps = dividends / shares

        annual.append({
            "fiscal_year": year,
            "fiscal_quarter": 0,
            "period_end": date(year, 12, 31),
            "announce_date": date(year + 1, 3, 31),
            "revenue": rev, "cost_of_revenue": cogs, "gross_profit": gross_profit,
            "operating_income": operating_income, "non_operating_income": non_op,
            "interest_expense": interest, "pretax_income": pretax, "income_tax": tax,
            "net_income": net_income, "eps": eps,
            "total_assets": total_assets, "total_liabilities": total_liabilities, "equity": equity,
            "current_assets": current_assets, "current_liabilities": current_liabilities,
            "cash": cash, "inventory": inv, "accounts_receivable": ar, "interest_bearing_debt": ibd,
            "operating_cash_flow": ocf, "investing_cash_flow": investing, "financing_cash_flow": financing,
            "capex": capex, "shares_outstanding": shares, "close_price": price,
            "cash_dividend_per_share": dps,
        })
        equity = equity + net_income - dividends

    quarterly = _quarterly_from_annual(annual, growth[-1], rng, shares, pe_target)
    return MockCompany(code, name, ind.name, market, arch,
                       f"{ind.name}（模擬企業，型態：{ARCHETYPE_LABELS[arch]}）", annual, quarterly)


FLOW_FIELDS = ["revenue", "cost_of_revenue", "gross_profit", "operating_income", "non_operating_income",
               "interest_expense", "pretax_income", "income_tax", "net_income", "operating_cash_flow",
               "investing_cash_flow", "financing_cash_flow", "capex"]
STOCK_FIELDS = ["total_assets", "total_liabilities", "equity", "current_assets", "current_liabilities", "cash",
                "inventory", "accounts_receivable", "interest_bearing_debt"]


def _quarterly_from_annual(annual: list[dict], g_next: float, rng: np.random.Generator,
                           shares: float, pe: float) -> list[dict]:
    by_year = {a["fiscal_year"]: a for a in annual}
    out: list[dict] = []
    q_end = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
    q_ann = {1: (5, 15), 2: (8, 14), 3: (11, 14), 4: (3, 31)}
    for (year, q) in QUARTERS:
        w = SEASONALITY * rng.uniform(0.95, 1.05, 4)
        w = w / w.sum()
        if year in by_year:
            base = by_year[year]
            prev = by_year.get(year - 1, base)
            row = {f: base[f] * w[q - 1] for f in FLOW_FIELDS}
            frac = q / 4
            for f in STOCK_FIELDS:
                row[f] = prev[f] + (base[f] - prev[f]) * frac
            price = base["close_price"] * rng.uniform(0.85, 1.15)
        else:
            # FY2026 Q1-Q3: continue from the same quarter of FY2025
            base_q = next(r for r in out if r["fiscal_year"] == year - 1 and r["fiscal_quarter"] == q)
            g = g_next + rng.normal(0, 0.03)
            row = {f: base_q[f] * (1 + g) for f in FLOW_FIELDS}
            last = out[-1]
            row_equity = last["equity"] + row["net_income"] * 0.6
            scale = row_equity / last["equity"] if last["equity"] else 1
            for f in STOCK_FIELDS:
                row[f] = last[f] * scale
            row["equity"] = row_equity
            price = base_q["close_price"] * (1 + g) * rng.uniform(0.9, 1.1)
        row["eps"] = row["net_income"] / shares
        row["shares_outstanding"] = shares
        row["close_price"] = max(price, 1.0)
        row["cash_dividend_per_share"] = None  # dividends are annual only
        m, d = q_end[q]
        am, ad = q_ann[q]
        row.update({
            "fiscal_year": year, "fiscal_quarter": q,
            "period_end": date(year, m, d),
            "announce_date": date(year + (1 if q == 4 else 0), am, ad),
        })
        out.append(row)
    return out


def _round_row(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if isinstance(v, float):
            out[k] = _r(v, 2) if k in ("eps", "close_price", "cash_dividend_per_share") else _r(v, 0)
        else:
            out[k] = v
    return out


def generate_dataset(seed: int = 20251231) -> list[MockCompany]:
    rng = np.random.default_rng(seed)
    companies: list[MockCompany] = []
    for idx, ind in enumerate(INDUSTRIES):
        for j, name in enumerate(ind.names):
            arch = ARCHETYPES[(idx * 3 + j) % len(ARCHETYPES)]
            code = f"S{idx + 1:02d}{j + 1:02d}"
            market = "上市" if (idx + j) % 3 != 0 else "上櫃"
            companies.append(_generate_company(code, name, ind, arch, market, rng))

    # ---- Deliberate data gaps (to exercise missing-data handling) ----
    by_code = {c.code: c for c in companies}
    # 1) Cash-flow statement missing for FY2022 in two companies.
    for code in ("S0203", "S0702"):
        for row in by_code[code].annual:
            if row["fiscal_year"] == 2022:
                for f in ("operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capex"):
                    row[f] = None
    # 2) A recently listed company: only FY2022 onwards.
    by_code["S0605"].annual = [r for r in by_code["S0605"].annual if r["fiscal_year"] >= 2022]
    by_code["S0605"].description += "；近年新上櫃，僅有 2022 年起之年度資料"
    # 3) Interest expense not disclosed.
    for row in by_code["S0402"].annual:
        row["interest_expense"] = None
    # 4) Latest annual report not yet available.
    by_code["S0903"].annual = [r for r in by_code["S0903"].annual if r["fiscal_year"] <= 2024]
    by_code["S0903"].description += "；2025 年度財報尚未公告（模擬資料缺漏）"

    for c in companies:
        c.annual = [_round_row(r) for r in c.annual]
        c.quarterly = [_round_row(r) for r in c.quarterly]
    return companies
