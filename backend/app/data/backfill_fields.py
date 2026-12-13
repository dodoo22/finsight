"""Fill newly added raw statement columns from the local FinMind cache (no API requests).

Usage:
    uv run python -m app.data.backfill_fields            # accounts_payable, ppe_net
    uv run python -m app.data.backfill_fields --dry-run  # report coverage only

Only the listed columns are written. Every row is rebuilt with the importer's own logic
(``finmind.build_company`` on the cached responses), and a row is updated only when the values the importer
would write for the columns that already exist are identical to the stored ones — so existing data is never
changed, and a row whose cache no longer matches the database is reported and skipped instead of guessed.
A value the source does not provide stays NULL (never 0).
"""

from __future__ import annotations

import argparse
import json

from sqlalchemy import select

from app import db
from app.data import finmind
from app.data.seed import create_tables
from app.indicators.dataset import invalidate_dataset
from app.models import RAW_FIELDS, Company, DataSyncLog, FinancialStatement, utcnow

NEW_FIELDS = ("accounts_payable", "ppe_net")
CHECK_FIELDS = ("revenue", "total_assets", "inventory", "accounts_receivable", "operating_cash_flow")
DATASETS = ("TaiwanStockFinancialStatements", "TaiwanStockBalanceSheet", "TaiwanStockCashFlowsStatement",
            "TaiwanStockPrice", "TaiwanStockDividend")


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))


def backfill(fields=NEW_FIELDS, dry_run: bool = False, log=print) -> dict:
    assert all(f in RAW_FIELDS for f in fields)
    infos = finmind.company_info(json.loads((finmind.CACHE_DIR / "TaiwanStockInfo.json").read_text()))
    stats = {"companies": 0, "rows": 0, "updated": 0, "filled": {f: 0 for f in fields}, "no_cache": [],
             "mismatch": []}
    with db.SessionLocal() as s:
        codes = s.scalars(select(Company.code).where(Company.data_source == finmind.SOURCE)).all()
        for code in codes:
            paths = [finmind.CACHE_DIR / f"{d}_{code}_{finmind.START_DATE}.json" for d in DATASETS]
            info = infos.get(code)
            if info is None or not all(p.exists() for p in paths):
                stats["no_cache"].append(code)
                continue
            ci = finmind.build_company(code, info, *[json.loads(p.read_text()) for p in paths])
            built = {("quarterly", r["fiscal_year"], r["fiscal_quarter"]): r for r in ci.quarterly}
            built.update({("annual", r["fiscal_year"], 0): r for r in ci.annual})
            stats["companies"] += 1
            for st in s.scalars(select(FinancialStatement).where(FinancialStatement.company_code == code)).all():
                stats["rows"] += 1
                b = built.get((st.period_type, st.fiscal_year, st.fiscal_quarter))
                if b is None or not all(_same(getattr(st, f), b.get(f)) for f in CHECK_FIELDS):
                    stats["mismatch"].append(f"{code} {st.period_type} {st.fiscal_year}Q{st.fiscal_quarter}")
                    continue
                changed = False
                for f in fields:
                    v = b.get(f)
                    if v is not None:
                        stats["filled"][f] += 1
                    if not _same(getattr(st, f), v):
                        setattr(st, f, v)
                        changed = True
                stats["updated"] += changed
        if dry_run:
            s.rollback()
        else:
            s.add(DataSyncLog(source=finmind.SOURCE, status="ok", record_count=stats["updated"], finished_at=utcnow(),
                              message=f"補齊財報欄位（{'、'.join(RAW_FIELDS[f][0] for f in fields)}）：本機 FinMind 快取，"
                                      f"{stats['companies']} 家、更新 {stats['updated']} 筆；未改動其他欄位"))
            s.commit()
    if not dry_run:
        invalidate_dataset()
    log(f"公司 {stats['companies']}，財報列 {stats['rows']}，更新 {stats['updated']}；"
        f"有值：{stats['filled']}；無快取 {len(stats['no_cache'])}；與快取不一致而略過 {len(stats['mismatch'])}")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description="以本機 FinMind 快取補齊新增的財報欄位")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    create_tables()
    backfill(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
