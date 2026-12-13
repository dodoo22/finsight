"""ORM models (database schema). See docs/ARCHITECTURE.md for the ER description.

Monetary amounts are stored in **thousand NTD (千元)**, the unit used by TWSE/TPEx/MOPS.
Share counts are stored in **thousand shares (千股)**. Per-share values are in NTD.
Quarterly flow items (revenue, net income, cash flows...) are **single-quarter** values; the
collector de-accumulates the year-to-date figures published by MOPS.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Raw statement fields. Single source of truth: the indicator registry and the mock generator use it.
RAW_FIELDS: dict[str, tuple[str, str, str]] = {
    # key: (中文名稱, 報表, 單位)
    "revenue": ("營業收入", "income", "千元"),
    "cost_of_revenue": ("營業成本", "income", "千元"),
    "gross_profit": ("營業毛利", "income", "千元"),
    "operating_income": ("營業利益", "income", "千元"),
    "non_operating_income": ("營業外收入及支出", "income", "千元"),
    "interest_expense": ("利息費用", "income", "千元"),
    "pretax_income": ("稅前淨利", "income", "千元"),
    "income_tax": ("所得稅費用", "income", "千元"),
    "net_income": ("稅後淨利", "income", "千元"),
    "eps": ("每股盈餘 EPS", "income", "元"),
    "total_assets": ("總資產", "balance", "千元"),
    "total_liabilities": ("總負債", "balance", "千元"),
    "equity": ("股東權益", "balance", "千元"),
    "current_assets": ("流動資產", "balance", "千元"),
    "current_liabilities": ("流動負債", "balance", "千元"),
    "cash": ("現金及約當現金", "balance", "千元"),
    "inventory": ("存貨", "balance", "千元"),
    "accounts_receivable": ("應收帳款", "balance", "千元"),
    "accounts_payable": ("應付帳款", "balance", "千元"),
    "ppe_net": ("不動產、廠房及設備淨額", "balance", "千元"),
    "interest_bearing_debt": ("有息負債", "balance", "千元"),
    "operating_cash_flow": ("營業活動現金流", "cashflow", "千元"),
    "investing_cash_flow": ("投資活動現金流", "cashflow", "千元"),
    "financing_cash_flow": ("籌資活動現金流", "cashflow", "千元"),
    "capex": ("資本支出", "cashflow", "千元"),
    "shares_outstanding": ("流通在外股數", "market", "千股"),
    "close_price": ("期末收盤價", "market", "元"),
    "cash_dividend_per_share": ("每股現金股利", "market", "元"),
}


class Company(Base):
    __tablename__ = "companies"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    industry: Mapped[str] = mapped_column(String(32), index=True)
    market: Mapped[str] = mapped_column(String(8))  # 上市 / 上櫃
    description: Mapped[str] = mapped_column(Text, default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    data_source: Mapped[str] = mapped_column(String(32), default="simulated")

    statements: Mapped[list[FinancialStatement]] = relationship(back_populates="company", cascade="all, delete-orphan")


class FinancialStatement(Base):
    __tablename__ = "financial_statements"
    __table_args__ = (UniqueConstraint("company_code", "period_type", "fiscal_year", "fiscal_quarter"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_code: Mapped[str] = mapped_column(ForeignKey("companies.code", ondelete="CASCADE"), index=True)
    period_type: Mapped[str] = mapped_column(String(10))  # annual / quarterly
    fiscal_year: Mapped[int] = mapped_column(Integer)
    fiscal_quarter: Mapped[int] = mapped_column(Integer, default=0)  # 0 for annual
    period_end: Mapped[date] = mapped_column(Date)
    announce_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_source: Mapped[str] = mapped_column(String(32), default="simulated")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)

    revenue: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_of_revenue: Mapped[float | None] = mapped_column(Float, nullable=True)
    gross_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    non_operating_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    interest_expense: Mapped[float | None] = mapped_column(Float, nullable=True)
    pretax_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    income_tax: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    eps: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_assets: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_liabilities: Mapped[float | None] = mapped_column(Float, nullable=True)
    equity: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_assets: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_liabilities: Mapped[float | None] = mapped_column(Float, nullable=True)
    cash: Mapped[float | None] = mapped_column(Float, nullable=True)
    inventory: Mapped[float | None] = mapped_column(Float, nullable=True)
    accounts_receivable: Mapped[float | None] = mapped_column(Float, nullable=True)
    accounts_payable: Mapped[float | None] = mapped_column(Float, nullable=True)
    ppe_net: Mapped[float | None] = mapped_column(Float, nullable=True)
    interest_bearing_debt: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_cash_flow: Mapped[float | None] = mapped_column(Float, nullable=True)
    investing_cash_flow: Mapped[float | None] = mapped_column(Float, nullable=True)
    financing_cash_flow: Mapped[float | None] = mapped_column(Float, nullable=True)
    capex: Mapped[float | None] = mapped_column(Float, nullable=True)
    shares_outstanding: Mapped[float | None] = mapped_column(Float, nullable=True)
    close_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    cash_dividend_per_share: Mapped[float | None] = mapped_column(Float, nullable=True)

    company: Mapped[Company] = relationship(back_populates="statements")


class Strategy(Base):
    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(32), default="custom")
    definition: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # research provenance of an improved strategy: parent strategy / version, target research industries,
    # hypothesis and reason (None for ordinary strategies)
    research: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    versions: Mapped[list[StrategyVersion]] = relationship(
        back_populates="strategy", cascade="all, delete-orphan", order_by="StrategyVersion.version"
    )


class StrategyVersion(Base):
    __tablename__ = "strategy_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    definition: Mapped[dict] = mapped_column(JSON)
    change_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    strategy: Mapped[Strategy] = relationship(back_populates="versions")


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_id: Mapped[int | None] = mapped_column(ForeignKey("strategies.id", ondelete="SET NULL"), nullable=True)
    strategy_name: Mapped[str] = mapped_column(String(80))
    strategy_version: Mapped[int] = mapped_column(Integer, default=1)
    definition: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)
    results: Mapped[list] = mapped_column(JSON)
    dataset_label: Mapped[str] = mapped_column(String(64), default="")
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WatchlistItem(Base):
    __tablename__ = "watchlist"

    code: Mapped[str] = mapped_column(ForeignKey("companies.code", ondelete="CASCADE"), primary_key=True)
    note: Mapped[str] = mapped_column(Text, default="")
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PaperTrade(Base):
    """A simulated (paper) purchase. Only the user's inputs are stored; fills, dividends and P&L are recomputed
    from real FinMind closes each time, so nothing here can drift from the data. No FK to companies on purpose:
    re-importing companies must never delete the user's trades."""

    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(64))
    buy_date: Mapped[date] = mapped_column(Date)  # the actual fill day (a trading day)
    shares: Mapped[int] = mapped_column(Integer)
    include_fees: Mapped[bool] = mapped_column(Boolean, default=True)
    include_dividends: Mapped[bool] = mapped_column(Boolean, default=True)
    sell_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # set by a simulated sale
    note: Mapped[str] = mapped_column(Text, default="")
    # where the idea came from: an analysis run, with the verdict and score the stock had there (snapshot)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    strategy_name: Mapped[str] = mapped_column(String(80), default="")
    classification: Mapped[str] = mapped_column(String(16), default="")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Experiment(Base):
    """A finished Research Lab experiment: full settings (strategy snapshots, parameters, seed), data context and
    raw results, so it can be inspected, re-run, copied, compared and exported later."""

    __tablename__ = "experiments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # backtest | compare | conditions | weights | missing
    name: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict] = mapped_column(JSON)
    meta: Mapped[dict] = mapped_column(JSON)       # data source, sample, periods, strategies (version + definition)
    summary: Mapped[dict] = mapped_column(JSON)    # headline numbers for lists and comparisons
    result: Mapped[dict] = mapped_column(JSON)
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResearchClassification(Base):
    """Research sub-industry of a company under one classification version (the original ``companies.industry``
    is never changed). Rows of a version are written once and never edited, so experiments that recorded the
    version can be traced back exactly."""

    __tablename__ = "research_classifications"
    __table_args__ = (UniqueConstraint("version", "code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version: Mapped[str] = mapped_column(String(48), index=True)
    code: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(64))
    raw_industry: Mapped[str] = mapped_column(String(32))
    research_industry: Mapped[str | None] = mapped_column(String(64), nullable=True)  # a key of research_industry
    status: Mapped[str] = mapped_column(String(16))  # classified | excluded | unclassified
    source: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text, default="")
    source_nodes: Mapped[list] = mapped_column(JSON, default=list)
    rule: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)  # date the source was read
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MetricPreferenceVersion(Base):
    """Default research settings of indicators, rule strategies and the Piotroski baseline (direction and selection
    spec), saved as a new version on every change. Formulas live in the indicator registry and are not stored here."""

    __tablename__ = "metric_preference_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version: Mapped[int] = mapped_column(Integer, unique=True)
    overrides: Mapped[dict] = mapped_column(JSON, default=dict)  # key -> {direction?, selection, note}; see metric_config
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResearchTemplate(Base):
    """A saved study setup (產業研究範本): reloadable, editable and deletable. Holds only experiment settings —
    the items' own default research settings stay with the items."""

    __tablename__ = "research_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(32), default="industry")
    params: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ResearchEvent(Base):
    """Interaction log for user studies. Only written when the user has given consent."""

    __tablename__ = "research_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)  # random, anonymous
    event_type: Mapped[str] = mapped_column(String(48), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class DataSyncLog(Base):
    __tablename__ = "data_sync_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text, default="")
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
