"""Create tables and seed the simulated dataset + preset strategies.

Usage:
    uv run python -m app.data.seed            # seed if empty
    uv run python -m app.data.seed --reset    # drop everything and re-seed
"""

from __future__ import annotations

import argparse

from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from app import db
from app.config import get_settings
from app.data.mock_generator import generate_dataset
from app.indicators.dataset import invalidate_dataset
from app.models import Company, DataSyncLog, FinancialStatement, Strategy, utcnow
from app.research.logger import research_settings
from app.strategies import service
from app.strategies.presets import PRESETS


# columns added after a table first shipped: (table, column, DDL type and default). create_all() only makes
# missing tables, so existing databases get these via ALTER TABLE; nothing is dropped or rewritten.
ADDED_COLUMNS = [
    ("paper_trades", "run_id", "INTEGER"),
    ("paper_trades", "strategy_name", "VARCHAR(80) NOT NULL DEFAULT ''"),
    ("paper_trades", "classification", "VARCHAR(16) NOT NULL DEFAULT ''"),
    ("paper_trades", "score", "FLOAT"),
    ("financial_statements", "accounts_payable", "FLOAT"),
    ("financial_statements", "ppe_net", "FLOAT"),
    ("strategies", "research", "JSON"),
]


def create_tables() -> None:
    db.Base.metadata.create_all(db.engine)
    insp = inspect(db.engine)
    with db.engine.begin() as conn:
        for table, col, ddl in ADDED_COLUMNS:
            if insp.has_table(table) and col not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))


def seed_mock_data(session: Session, seed: int) -> int:
    companies = generate_dataset(seed)
    n = 0
    for mc in companies:
        session.add(Company(code=mc.code, name=mc.name, industry=mc.industry, market=mc.market,
                            description=mc.description, is_simulated=True, data_source="simulated"))
        for ptype, rows in (("annual", mc.annual), ("quarterly", mc.quarterly)):
            for r in rows:
                session.add(FinancialStatement(company_code=mc.code, period_type=ptype, data_source="simulated",
                                               is_simulated=True, **r))
                n += 1
    session.add(DataSyncLog(source="simulated", status="ok", record_count=n, finished_at=utcnow(),
                            message=f"已產生 {len(companies)} 家模擬企業、{n} 筆財報（seed={seed}）"))
    session.commit()
    return n


def seed_presets(session: Session) -> None:
    for p in PRESETS:
        service.create(session, p["name"], p["description"], p["definition"], p["category"], change_note="系統預設範例策略")


def ensure_seeded(reset: bool = False) -> None:
    if reset:
        db.Base.metadata.drop_all(db.engine)
    create_tables()
    with db.SessionLocal() as s:
        if s.scalar(select(func.count()).select_from(Company)) == 0:
            seed_mock_data(s, get_settings().mock_seed)
        if s.scalar(select(func.count()).select_from(Strategy)) == 0:
            seed_presets(s)
        research_settings(s)  # create the settings row (and its export salt) up front
    invalidate_dataset()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="drop all tables and re-seed")
    args = ap.parse_args()
    ensure_seeded(reset=args.reset)
    print("database ready:", get_settings().database_url)


if __name__ == "__main__":
    main()
