"""Accumulation-signal alert detection — the daily batch counterpart to
pattern_alerts.py, but for a genuinely different kind of signal: a
sustained delivery staircase and/or a unanimous bullish 3-way vote
(delivery / OBV / Breakout-Retracement), rather than a historical-match
event. No pre-filter exists for this check the way percentile ranking
pre-filtered pattern_alerts' candidate set — this check IS the filter,
so it runs across the whole universe. Verified against live data at
authoring time: ~14.7ms/symbol (DB load dominates; the actual
computation is a few ms), ~47s for the full ~3,195-symbol universe.

Qualifying rule, verified against live data before picking it: the
naive "staircase active OR any-bullish-no-bearish vote" was checked and
found to fire on ~20% of the market (~626/day extrapolated) — the same
over-loose-threshold failure mode pattern_alerts' original fixed
threshold had. Tightened to staircase.days >= 8 (roughly the upper tier
of actual run lengths, not the bare 5-day KPI-cell floor) OR a
UNANIMOUS bullish vote (every available leg agrees, not just "no
dissent") -> ~4.9% (~156/day extrapolated), a defensible middle ground.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.staircase_alert import StaircaseAlert
from app.engines.data.universe import get_etf_excluded_symbols
from app.engines.research.delivery_volume import delivery_staircase, delivery_summary, delivery_trend_5v15
from app.engines.research.stock_profile import load_price_history

logger = logging.getLogger(__name__)

STAIRCASE_ALERT_ENGINE_VERSION = "1.0.0-quantora-1"

# Stricter than the 5-day floor used for the per-stock KPI cell (that
# threshold is fine for "is this stock, which I'm already looking at,
# showing something notable" — too loose for "which of 3,195 stocks
# should get a daily alert").
STAIRCASE_ALERT_MIN_DAYS = 8
MIN_BARS = 24  # matches delivery_staircase()'s own floor (_STAIRCASE_MIN_DAYS + 3 = 8, plus room for trend/OBV/breakout warmup)


def _all_symbols() -> list[str]:
    with engine.connect() as con:
        rows = con.execute(text("SELECT DISTINCT symbol FROM india.prices")).fetchall()
    excluded = get_etf_excluded_symbols()
    return [r[0] for r in rows if r[0] not in excluded]


def _latest_trading_date():
    with engine.connect() as con:
        return con.execute(text("SELECT MAX(date) FROM india.prices")).scalar()


def detect_staircase_alert_for_symbol(symbol: str, df: pd.DataFrame) -> dict | None:
    """Reuses the exact same functions the Delivery tab's KPI row and
    summary card already call — no duplicated vote logic."""
    if len(df) < MIN_BARS:
        return None

    staircase = delivery_staircase(df)
    trend = delivery_trend_5v15(df)
    lean_kpi_row = {"delivery_staircase": staircase, "delivery_trend_5v15": trend}
    summary = delivery_summary(df, lean_kpi_row)

    staircase_qualifies = staircase["active"] and staircase["days"] >= STAIRCASE_ALERT_MIN_DAYS
    vote_qualifies = summary["unanimous_bullish"]
    if not (staircase_qualifies or vote_qualifies):
        return None

    if staircase_qualifies and vote_qualifies:
        trigger_type = "both"
    elif staircase_qualifies:
        trigger_type = "staircase"
    else:
        trigger_type = "vote"

    as_of = df.iloc[-1]["DATE"]
    return {
        "symbol": symbol,
        "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
        "trigger_type": trigger_type,
        "staircase_active": bool(staircase["active"]),
        "staircase_days": int(staircase["days"]),
        "vote_headline": summary["headline"],
        "vote_sentence": summary["sentence"],
        "obv_divergence": summary["obv_divergence"],
        "breakout_verdict": summary["breakout_verdict"],
    }


def upsert_staircase_alert(alert: dict) -> None:
    """Upserts on (symbol, as_of_date) — same convention as
    upsert_verdict() / upsert_pattern_alert()."""
    stmt = pg_insert(StaircaseAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=STAIRCASE_ALERT_ENGINE_VERSION,
        trigger_type=alert["trigger_type"],
        staircase_active=alert["staircase_active"],
        staircase_days=alert["staircase_days"],
        vote_headline=alert["vote_headline"],
        vote_sentence=alert["vote_sentence"],
        obv_divergence=alert["obv_divergence"],
        breakout_verdict=alert["breakout_verdict"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "trigger_type": stmt.excluded.trigger_type,
            "staircase_active": stmt.excluded.staircase_active,
            "staircase_days": stmt.excluded.staircase_days,
            "vote_headline": stmt.excluded.vote_headline,
            "vote_sentence": stmt.excluded.vote_sentence,
            "obv_divergence": stmt.excluded.obv_divergence,
            "breakout_verdict": stmt.excluded.breakout_verdict,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_staircase_alert_detection() -> dict:
    """Orchestrator: this check IS the filter (no cheap pre-filter
    exists), so it loops the whole universe, not a pre-narrowed
    candidate set. Same skip-and-log resilience as recompute_verdicts()
    / run_pattern_alert_detection()."""
    symbols = _all_symbols()
    latest_trading_date = _latest_trading_date()
    ok, failed, skipped, stale, both_count = 0, 0, 0, 0, 0
    t0 = time.time()

    for symbol in symbols:
        try:
            df = load_price_history(symbol)
            if len(df) == 0:
                skipped += 1
                continue
            # A symbol whose latest row isn't from the universe's most
            # recent trading day is stale (delisted, suspended, feed
            # gap) — same freshness guard already used in
            # compute_qualifying_symbols() (pattern_alerts.py). Without
            # it, a years-old "latest" row gets stored as if it newly
            # qualified today, polluting available_dates with dates
            # that were never a real daily batch run.
            last_date = df.iloc[-1]["DATE"]
            last_date = last_date.date() if hasattr(last_date, "date") else last_date
            if last_date != latest_trading_date:
                stale += 1
                continue
            alert = detect_staircase_alert_for_symbol(symbol, df)
            if alert is None:
                skipped += 1
                continue
            upsert_staircase_alert(alert)
            ok += 1
            if alert["trigger_type"] == "both":
                both_count += 1
        except Exception:
            logger.exception("staircase alert detection failed for %s", symbol)
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {
        "total": len(symbols),
        "ok": ok,
        "failed": failed,
        "skipped": skipped,
        "stale": stale,
        "both_triggers": both_count,
        "elapsed_sec": elapsed,
    }
    logger.info("staircase alert detection complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan tab's Accumulation Signals section
# ---------------------------------------------------------------------------

def get_staircase_alerts_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.staircase_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "alerts": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, trigger_type, staircase_active, staircase_days,
                       vote_headline, vote_sentence, obv_divergence, breakout_verdict
                FROM india.staircase_alerts
                WHERE as_of_date = :d
                ORDER BY staircase_days DESC, symbol
                """
            ),
            {"d": selected},
        ).mappings().all()

    alerts = [dict(r) for r in rows]

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "alerts": alerts,
    }
