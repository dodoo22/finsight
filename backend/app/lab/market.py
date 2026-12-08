"""Cached real market data for research: daily closes, dividend records and the market benchmark.

Research runs read the FinMind cache written by the import (no request per company). Only the benchmark
(TAIEX total-return index) may be fetched, once, when it is not cached yet; if FinMind refuses (quota), the
benchmark is reported as unavailable instead of being approximated.
"""

from __future__ import annotations

import json
import threading
import time
from functools import lru_cache

from app.data import finmind

BENCHMARK = ("TaiwanStockTotalReturnIndex", "TAIEX")
BENCHMARK_LABEL = "加權股價報酬指數（TAIEX 含息總報酬，FinMind）"


def _path(dataset: str, code: str):
    return finmind.CACHE_DIR / f"{dataset}_{code}_{finmind.START_DATE}.json"


@lru_cache(maxsize=4096)
def _prices(code: str) -> tuple[tuple[str, float], ...]:
    p = _path("TaiwanStockPrice", code)
    if not p.exists():
        return ()
    rows = json.loads(p.read_text())
    out = sorted((str(r["date"]), float(r["close"])) for r in rows if r.get("close") and float(r["close"]) > 0)
    return tuple(out)


def prices(code: str) -> tuple[tuple[str, float], ...]:
    """Ascending (ISO date, close) pairs, unadjusted; empty when the company has no cached prices."""
    return _prices(code)


@lru_cache(maxsize=4096)
def _dividends(code: str) -> tuple | None:
    p = _path("TaiwanStockDividend", code)
    if not p.exists():
        return None
    return tuple(json.loads(p.read_text()))


def dividends(code: str) -> tuple | None:
    """Raw FinMind dividend records, or None when the company has no cached dividend file."""
    return _dividends(code)


def clear_cache() -> None:
    _prices.cache_clear()
    _dividends.cache_clear()


_bench_lock = threading.Lock()
_bench_fail: dict = {"at": 0.0, "reason": None}
BENCH_RETRY = 600  # seconds between fetch attempts after a failure


def benchmark() -> tuple[tuple[tuple[str, float], ...], str | None]:
    """(series, reason). Series is empty with a reason when the benchmark is unavailable."""
    ds, did = BENCHMARK
    p = _path(ds, did)
    if not p.exists():
        with _bench_lock:
            if time.time() - _bench_fail["at"] < BENCH_RETRY:
                return (), _bench_fail["reason"]
            from app.config import get_settings
            try:
                client = finmind.FinMindClient(token=get_settings().finmind_token, log=lambda *_: None)
                rows = client._fetch(ds, did, finmind.START_DATE)
                if not rows:
                    raise finmind.FinMindError("回傳空資料")
                p.write_text(json.dumps(rows, ensure_ascii=False))
            except Exception as e:  # quota, network, unknown dataset: report, never approximate
                _bench_fail.update(at=time.time(), reason=f"無法取得大盤總報酬指數：{e}")
                return (), _bench_fail["reason"]
    rows = json.loads(p.read_text())
    series = tuple(sorted((str(r["date"]), float(r.get("price") or r.get("close") or 0)) for r in rows
                          if (r.get("price") or r.get("close"))))
    return series, None if series else "大盤總報酬指數資料為空"
