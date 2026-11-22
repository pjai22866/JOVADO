"""Batch job: recompute the Smart Engine verdict for every symbol with
price history, and upsert each into india.verdict_cache.

Per the FastAPI port plan's decision, this is meant to run in-process as
the LAST step of the daily NSE data fetch job, right after that job
finishes writing today's rows to india.prices — not as a separately
scheduled job. The daily fetch job itself isn't ported yet, so for now
this runs standalone:

    backend/.venv/bin/python -m app.engines.data.jobs.recompute_verdicts

Once the fetch job exists, it should import and call
`recompute_all_verdicts()` as its final step instead of this being run
by hand.
"""
from __future__ import annotations

import logging
import time

import pandas as pd
from sqlalchemy import text

from app.db.base import engine
from app.engines.data.universe import get_etf_excluded_symbols
from app.engines.smart_engine.cache import upsert_verdict
from app.engines.smart_engine.full_analysis import full_analysis

logger = logging.getLogger(__name__)

MIN_BARS = 30  # matches full_analysis()'s own "insufficient data" floor


def _all_symbols() -> list[str]:
    with engine.connect() as con:
        rows = con.execute(text("SELECT DISTINCT symbol FROM india.prices")).fetchall()
    excluded = get_etf_excluded_symbols()
    return [r[0] for r in rows if r[0] not in excluded]


def _load_price_history(symbol: str) -> pd.DataFrame:
    with engine.connect() as con:
        df = pd.read_sql(
            text("SELECT * FROM india.prices WHERE symbol=:symbol ORDER BY date"),
            con, params={"symbol": symbol})
    return df.rename(columns={"date": "DATE"})


def recompute_all_verdicts() -> dict:
    """Runs full_analysis() for every symbol and upserts the result into
    india.verdict_cache. A failure on one symbol is caught and logged, not
    allowed to abort the batch — matches the source project's
    skip-and-log resilience style (e.g. the SQLite backfill job)."""
    symbols = _all_symbols()
    ok, failed, skipped = 0, 0, 0
    t0 = time.time()

    for symbol in symbols:
        try:
            df = _load_price_history(symbol)
            if len(df) < MIN_BARS:
                skipped += 1
                continue
            result = full_analysis(symbol, df=df)
            if "error" in result:
                skipped += 1
                continue
            upsert_verdict(symbol, result, as_of_date=pd.Timestamp(df["DATE"].iloc[-1]).date())
            ok += 1
        except Exception:
            logger.exception("verdict recompute failed for %s", symbol)
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"total": len(symbols), "ok": ok, "failed": failed,
               "skipped": skipped, "elapsed_sec": elapsed}
    logger.info("verdict recompute complete: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(recompute_all_verdicts())
