"""Financial indicator registry — the single, public definition of every metric.

Each metric documents: formula, unit, applicable frequency, and how missing / invalid inputs are
handled. These definitions are served at ``GET /api/meta/metrics`` and shown in the UI so every
number can be traced back to its formula.

Conventions
-----------
* ``percent`` metrics are expressed in percentage points (ROE 18.5 means 18.5%).
* "Average" balances use (期初 + 期末) / 2, where 期初 is the previous period-end of the same series.
  If the opening balance is unavailable the metric is reported as missing (never silently using
  the closing balance), because that would change the definition.
* Quarterly ROE / ROA / ROIC / 資產週轉率 are annualised (× 4). Quarterly growth rates are YoY
  (vs. the same quarter of the previous year).
* Quarterly P/E uses trailing-twelve-month EPS (sum of the last four quarters).
* A metric is ``None`` (missing) whenever an input is missing or a denominator makes the ratio
  meaningless (e.g. ≤ 0 equity for ROE, ≤ 0 EPS for P/E). The reason is recorded; missing data is
  **never** interpreted as poor performance.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from app.models import RAW_FIELDS

TW_STATUTORY_TAX = 0.20


class MissingValue(Exception):
    def __init__(self, reason: str, code: str = "missing_input"):
        super().__init__(reason)
        self.reason = reason
        self.code = code


class Ctx:
    """Access to one company's statement series at a given period index."""

    def __init__(self, rows: list[dict], idx: int, frequency: str):
        self.rows = rows
        self.idx = idx
        self.frequency = frequency
        self.inputs: dict[str, float] = {}

    @property
    def yoy_lag(self) -> int:
        return 1 if self.frequency == "annual" else 4

    @property
    def annualise(self) -> float:
        return 1.0 if self.frequency == "annual" else 4.0

    def label(self, lag: int = 0) -> str:
        j = self.idx - lag
        if j < 0:
            return "?"
        return self.rows[j]["label"]

    def raw(self, f: str, lag: int = 0) -> float:
        j = self.idx - lag
        if j < 0:
            raise MissingValue(f"缺少 {self.label(0)} 之前第 {lag} 期資料", "insufficient_history")
        row = self.rows[j]
        if row is None or row.get("_absent"):
            raise MissingValue(f"缺少 {row['label'] if row else '?'} 期間財報", "insufficient_history")
        v = row.get(f)
        if v is None:
            raise MissingValue(f"{row['label']}「{RAW_FIELDS[f][0]}」無資料", "missing_input")
        key = f if lag == 0 else f"{f}@{row['label']}"
        self.inputs[key] = v
        return float(v)

    def avg(self, f: str) -> float:
        return (self.raw(f, 0) + self.raw(f, 1)) / 2

    def ttm(self, f: str) -> float:
        if self.frequency == "annual":
            return self.raw(f)
        return sum(self.raw(f, k) for k in range(4))


def _pos(x: float, what: str) -> float:
    if x <= 0:
        raise MissingValue(f"{what} ≤ 0，比率不具意義", "invalid_denominator")
    return x


def _nonzero(x: float, what: str) -> float:
    if x == 0:
        raise MissingValue(f"{what} 為 0，無法計算", "invalid_denominator")
    return x


@dataclass
class MetricDef:
    key: str
    name: str
    unit: str  # percent | times | twd_k | twd | shares_k
    category: str
    formula: str
    compute: Callable[[Ctx], float]
    higher_is_better: bool | None = True
    description: str = ""
    frequencies: tuple[str, ...] = ("annual", "quarterly")
    missing_rule: str = "任一輸入缺漏即為缺失值"
    statement: str = "derived"
    tags: list[str] = field(default_factory=list)

    def public(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "unit": self.unit,
            "category": self.category,
            "formula": self.formula,
            "higher_is_better": self.higher_is_better,
            "description": self.description,
            "frequencies": list(self.frequencies),
            "missing_rule": self.missing_rule,
            "statement": self.statement,
        }


METRICS: dict[str, MetricDef] = {}


def _reg(m: MetricDef) -> None:
    METRICS[m.key] = m


# ---------------------------------------------------------------- raw statement items
_RAW_CATEGORY = {"income": "損益表", "balance": "資產負債表", "cashflow": "現金流量表", "market": "市場資料"}
_RAW_UNIT = {"千元": "twd_k", "元": "twd", "千股": "shares_k"}
_RAW_HIB = {"cost_of_revenue": None, "income_tax": None, "interest_expense": False, "total_liabilities": False,
            "current_liabilities": False, "inventory": None, "accounts_receivable": None, "capex": None,
            "interest_bearing_debt": False, "investing_cash_flow": None, "financing_cash_flow": None,
            "shares_outstanding": None, "close_price": None, "total_assets": None}
for _k, (_zh, _stmt, _unit) in RAW_FIELDS.items():
    _reg(MetricDef(
        key=_k, name=_zh, unit=_RAW_UNIT[_unit], category=_RAW_CATEGORY[_stmt],
        formula=f"財報原始項目：{_zh}", compute=(lambda f: (lambda c: c.raw(f)))(_k),
        higher_is_better=_RAW_HIB.get(_k, True), statement=_stmt,
        frequencies=("annual",) if _k == "cash_dividend_per_share" else ("annual", "quarterly"),
        missing_rule="原始資料缺漏即為缺失值",
        description="季資料之流量項目為單季數值" if _stmt in ("income", "cashflow") else "",
    ))

# ---------------------------------------------------------------- derived
_reg(MetricDef("free_cash_flow", "自由現金流", "twd_k", "現金流量",
               "營業活動現金流 − 資本支出", lambda c: c.raw("operating_cash_flow") - c.raw("capex")))
_reg(MetricDef("gross_margin", "毛利率", "percent", "獲利能力",
               "營業毛利 ÷ 營業收入 × 100%",
               lambda c: c.raw("gross_profit") / _pos(c.raw("revenue"), "營業收入") * 100,
               missing_rule="營業收入 ≤ 0 時為缺失值"))
_reg(MetricDef("operating_margin", "營業利益率", "percent", "獲利能力",
               "營業利益 ÷ 營業收入 × 100%",
               lambda c: c.raw("operating_income") / _pos(c.raw("revenue"), "營業收入") * 100,
               missing_rule="營業收入 ≤ 0 時為缺失值"))
_reg(MetricDef("net_margin", "淨利率", "percent", "獲利能力",
               "稅後淨利 ÷ 營業收入 × 100%",
               lambda c: c.raw("net_income") / _pos(c.raw("revenue"), "營業收入") * 100,
               missing_rule="營業收入 ≤ 0 時為缺失值"))
_reg(MetricDef("roe", "ROE 股東權益報酬率", "percent", "獲利能力",
               "稅後淨利 ÷ 平均股東權益 × 100%（平均 = (期初+期末)/2；季資料年化 ×4）",
               lambda c: c.raw("net_income") * c.annualise / _pos(c.avg("equity"), "平均股東權益") * 100,
               missing_rule="缺少期初權益或平均權益 ≤ 0 時為缺失值"))
_reg(MetricDef("roa", "ROA 資產報酬率", "percent", "獲利能力",
               "稅後淨利 ÷ 平均總資產 × 100%（季資料年化 ×4）",
               lambda c: c.raw("net_income") * c.annualise / _pos(c.avg("total_assets"), "平均總資產") * 100,
               missing_rule="缺少期初總資產時為缺失值"))


def _roic(c: Ctx) -> float:
    pretax = c.raw("pretax_income")
    tax = c.raw("income_tax")
    t = tax / pretax if pretax > 0 else TW_STATUTORY_TAX
    if not 0 <= t <= 0.5:
        t = TW_STATUTORY_TAX
    nopat = c.raw("operating_income") * (1 - t) * c.annualise
    ic_now = c.raw("equity") + c.raw("interest_bearing_debt") - c.raw("cash")
    ic_prev = c.raw("equity", 1) + c.raw("interest_bearing_debt", 1) - c.raw("cash", 1)
    return nopat / _pos((ic_now + ic_prev) / 2, "平均投入資本") * 100


_reg(MetricDef("roic", "ROIC 投入資本報酬率", "percent", "獲利能力",
               "NOPAT ÷ 平均投入資本 × 100%；NOPAT = 營業利益 × (1 − 有效稅率)，"
               "投入資本 = 股東權益 + 有息負債 − 現金；有效稅率 = 所得稅 ÷ 稅前淨利（不在 0–50% 時採法定 20%）",
               _roic, missing_rule="缺少期初資料或平均投入資本 ≤ 0 時為缺失值"))
_reg(MetricDef("debt_ratio", "負債比率", "percent", "財務結構",
               "總負債 ÷ 總資產 × 100%",
               lambda c: c.raw("total_liabilities") / _pos(c.raw("total_assets"), "總資產") * 100,
               higher_is_better=False))
_reg(MetricDef("equity_multiplier", "權益乘數（財務槓桿）", "times", "財務結構",
               "總資產 ÷ 股東權益",
               lambda c: c.raw("total_assets") / _pos(c.raw("equity"), "股東權益"),
               higher_is_better=False, missing_rule="股東權益 ≤ 0 時為缺失值"))
_reg(MetricDef("current_ratio", "流動比率", "times", "償債能力",
               "流動資產 ÷ 流動負債",
               lambda c: c.raw("current_assets") / _pos(c.raw("current_liabilities"), "流動負債")))
_reg(MetricDef("quick_ratio", "速動比率", "times", "償債能力",
               "(流動資產 − 存貨) ÷ 流動負債",
               lambda c: (c.raw("current_assets") - c.raw("inventory")) / _pos(c.raw("current_liabilities"), "流動負債")))
_reg(MetricDef("interest_coverage", "利息保障倍數", "times", "償債能力",
               "(稅前淨利 + 利息費用) ÷ 利息費用",
               lambda c: (c.raw("pretax_income") + c.raw("interest_expense")) / _pos(c.raw("interest_expense"), "利息費用"),
               missing_rule="無利息費用（= 0）時不適用，列為缺失值而非表現不佳"))


def _growth(field_key: str, label: str):
    def fn(c: Ctx) -> float:
        cur = c.raw(field_key)
        prev = c.raw(field_key, c.yoy_lag)
        return (cur / _pos(prev, f"基期{label}") - 1) * 100
    return fn


_reg(MetricDef("revenue_growth", "營收成長率", "percent", "成長性",
               "(本期營收 ÷ 上期營收 − 1) × 100%（季資料為年增率 YoY）", _growth("revenue", "營收"),
               missing_rule="基期營收 ≤ 0 或缺漏時為缺失值"))
_reg(MetricDef("net_income_growth", "淨利成長率", "percent", "成長性",
               "(本期淨利 ÷ 上期淨利 − 1) × 100%（季資料為 YoY）", _growth("net_income", "淨利"),
               missing_rule="基期淨利 ≤ 0 時成長率不具意義，列為缺失值"))
_reg(MetricDef("eps_growth", "EPS 成長率", "percent", "成長性",
               "(本期 EPS ÷ 上期 EPS − 1) × 100%（季資料為 YoY）", _growth("eps", "EPS"),
               missing_rule="基期 EPS ≤ 0 時列為缺失值"))
_reg(MetricDef("asset_turnover", "資產週轉率", "times", "經營效率",
               "營業收入 ÷ 平均總資產（季資料年化 ×4）",
               lambda c: c.raw("revenue") * c.annualise / _pos(c.avg("total_assets"), "平均總資產")))
_reg(MetricDef("ocf_to_net_income", "營業現金流 ÷ 淨利", "times", "盈餘品質",
               "營業活動現金流 ÷ 稅後淨利",
               lambda c: c.raw("operating_cash_flow") / _pos(c.raw("net_income"), "稅後淨利"),
               missing_rule="淨利 ≤ 0 時比率不具意義，列為缺失值"))
_reg(MetricDef("non_operating_ratio", "業外損益占稅前淨利比", "percent", "盈餘品質",
               "營業外收入及支出 ÷ 稅前淨利 × 100%",
               lambda c: c.raw("non_operating_income") / _pos(c.raw("pretax_income"), "稅前淨利") * 100,
               higher_is_better=False, missing_rule="稅前淨利 ≤ 0 時列為缺失值"))
_reg(MetricDef("fcf_margin", "自由現金流量率", "percent", "現金流量",
               "(營業現金流 − 資本支出) ÷ 營業收入 × 100%",
               lambda c: (c.raw("operating_cash_flow") - c.raw("capex")) / _pos(c.raw("revenue"), "營業收入") * 100))
_reg(MetricDef("ocf_margin", "營業現金流量率", "percent", "現金流量",
               "營業活動現金流 ÷ 營業收入 × 100%",
               lambda c: c.raw("operating_cash_flow") / _pos(c.raw("revenue"), "營業收入") * 100,
               missing_rule="營業收入 ≤ 0 時為缺失值"))
_reg(MetricDef("capex_to_revenue", "資本支出／營收", "percent", "現金流量",
               "資本支出（取得不動產、廠房及設備，以正數儲存）÷ 營業收入 × 100%",
               lambda c: c.raw("capex") / _pos(c.raw("revenue"), "營業收入") * 100,
               higher_is_better=None, missing_rule="營業收入 ≤ 0 或資本支出無資料時為缺失值（不視為 0）"))
_reg(MetricDef("inventory_turnover", "存貨週轉率", "times", "經營效率",
               "營業成本 ÷ 平均存貨（平均 = (期初+期末)/2；季資料年化 ×4）",
               lambda c: _pos(c.raw("cost_of_revenue"), "營業成本") * c.annualise / _pos(c.avg("inventory"), "平均存貨"),
               missing_rule="缺少期初存貨、平均存貨 ≤ 0 或營業成本 ≤ 0 時為缺失值"))
_reg(MetricDef("fixed_asset_turnover", "固定資產週轉率", "times", "經營效率",
               "營業收入 ÷ 平均不動產、廠房及設備淨額（平均 = (期初+期末)/2；季資料年化 ×4）",
               lambda c: c.raw("revenue") * c.annualise / _pos(c.avg("ppe_net"), "平均不動產、廠房及設備淨額"),
               missing_rule="缺少期初資料或平均不動產、廠房及設備淨額 ≤ 0 時為缺失值"))


def _days(stock: str, flow: str, flow_label: str):
    def fn(c: Ctx) -> float:
        return c.avg(stock) / _pos(c.raw(flow), flow_label) * 365
    return fn


_reg(MetricDef("days_inventory", "存貨週轉天數 DIO", "days", "經營效率",
               "平均存貨 ÷ 營業成本 × 365", _days("inventory", "cost_of_revenue", "營業成本"),
               higher_is_better=False, frequencies=("annual",),
               missing_rule="僅提供年度資料；缺少期初存貨或營業成本 ≤ 0 時為缺失值"))
_reg(MetricDef("days_receivable", "應收帳款週轉天數 DSO", "days", "經營效率",
               "平均應收帳款及票據 ÷ 營業收入 × 365", _days("accounts_receivable", "revenue", "營業收入"),
               higher_is_better=False, frequencies=("annual",),
               missing_rule="僅提供年度資料；缺少期初應收帳款或營業收入 ≤ 0 時為缺失值"))
_reg(MetricDef("days_payable", "應付帳款週轉天數 DPO", "days", "經營效率",
               "平均應付帳款 ÷ 營業成本 × 365", _days("accounts_payable", "cost_of_revenue", "營業成本"),
               higher_is_better=None, frequencies=("annual",),
               missing_rule="僅提供年度資料；缺少期初應付帳款或營業成本 ≤ 0 時為缺失值"))
_reg(MetricDef("cash_conversion_cycle", "現金轉換週期 CCC", "days", "經營效率",
               "存貨週轉天數 + 應收帳款週轉天數 − 應付帳款週轉天數（各以期初期末平均餘額、365 天計）",
               lambda c: (_days("inventory", "cost_of_revenue", "營業成本")(c)
                          + _days("accounts_receivable", "revenue", "營業收入")(c)
                          - _days("accounts_payable", "cost_of_revenue", "營業成本")(c)),
               higher_is_better=False, frequencies=("annual",),
               missing_rule="僅提供年度資料；存貨、應收帳款、應付帳款任一項缺期初或期末資料即為缺失值（不以 0 代替）"))
_reg(MetricDef("book_value_per_share", "每股淨值", "twd", "評價",
               "股東權益 ÷ 流通在外股數",
               lambda c: c.raw("equity") / _pos(c.raw("shares_outstanding"), "股數")))
_reg(MetricDef("pe", "本益比 P/E", "times", "評價",
               "期末收盤價 ÷ 每股盈餘（季資料採近四季 EPS 合計）",
               lambda c: c.raw("close_price") / _pos(round(c.ttm("eps"), 4), "EPS"),  # EPS 公布到小數 2 位；去除加總浮點誤差
               higher_is_better=False, missing_rule="EPS ≤ 0 時不計算本益比（與證交所定義一致）"))
_reg(MetricDef("pb", "股價淨值比 P/B", "times", "評價",
               "期末收盤價 ÷ 每股淨值",
               lambda c: c.raw("close_price") / _pos(c.raw("equity") / _pos(c.raw("shares_outstanding"), "股數"), "每股淨值"),
               higher_is_better=False))
_reg(MetricDef("dividend_yield", "現金殖利率", "percent", "評價",
               "每股現金股利 ÷ 期末收盤價 × 100%",
               lambda c: c.raw("cash_dividend_per_share") / _pos(c.raw("close_price"), "股價") * 100,
               frequencies=("annual",), missing_rule="僅提供年度資料"))

CATEGORY_ORDER = ["獲利能力", "成長性", "財務結構", "償債能力", "現金流量", "盈餘品質", "經營效率", "評價",
                  "損益表", "資產負債表", "現金流量表", "市場資料"]

UNIT_LABEL = {"percent": "%", "times": "倍", "twd_k": "千元", "twd": "元", "shares_k": "千股", "days": "天"}


def get_metric(key: str) -> MetricDef | None:
    return METRICS.get(key)
