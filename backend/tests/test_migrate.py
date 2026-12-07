"""create_tables() adds columns that shipped later, without touching existing rows."""

from sqlalchemy import create_engine, inspect, text

from app import db
from app.data import seed


def test_added_columns_are_created_and_rows_kept(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:  # the first paper_trades schema, with one trade in it
        c.execute(text("CREATE TABLE paper_trades (id INTEGER PRIMARY KEY, code VARCHAR(16), name VARCHAR(64), "
                       "buy_date DATE, shares INTEGER, include_fees BOOLEAN, include_dividends BOOLEAN, "
                       "sell_date DATE, note TEXT, created_at DATETIME)"))
        c.execute(text("INSERT INTO paper_trades (code, name, buy_date, shares, include_fees, include_dividends, note) "
                       "VALUES ('2330', '台積電', '2025-12-08', 1000, 1, 1, '')"))
    monkeypatch.setattr(db, "engine", eng)
    seed.create_tables()
    seed.create_tables()  # idempotent
    cols = {c["name"] for c in inspect(eng).get_columns("paper_trades")}
    assert {"run_id", "strategy_name", "classification", "score"} <= cols
    with eng.connect() as c:
        assert c.execute(text("SELECT code, shares, strategy_name, run_id FROM paper_trades")).all() == [("2330", 1000, "", None)]
