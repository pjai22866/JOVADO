"""Updated CSS Scan — the user's verified 09-10-2026 Chartink rule.

This replaces the legacy RSI(5)-based CSS interpretation. It is the same
calm/contraction structure as the supplied updated CSS formula, with the
user's ₹10 Cr 20/100-day turnover threshold (not Shortlist's ₹20 Cr).

The formula contains a second OR branch which repeats every base condition
and additionally requires ATR(50)/close > 3%. That branch is a strict subset
of the first branch, so evaluating the base branch once is logically identical.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.css_alert import CssAlert
from app.engines.data.universe import get_etf_excluded_symbols

logger = logging.getLogger(__name__)

CSS_ENGINE_VERSION = "2.0.0-updated-chartink-rule"
MIN_TURNOVER = 100_000_000


def _atr(frame: pd.DataFrame, period: int) -> pd.Series:
    high, low, close = frame["high"], frame["low"], frame["close"]
    true_range = pd.concat(
        [high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1
    ).max(axis=1)
    return true_range.rolling(period).mean()


def _wilder_rsi(close: pd.Series, period: int = 7) -> pd.Series:
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1.0 / period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1.0 / period, adjust=False).mean()
    relative_strength = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + relative_strength))


def _load_all_prices() -> pd.DataFrame:
    with engine.connect() as connection:
        frame = pd.read_sql(
            text(
                """
                SELECT symbol, date, high, low, close, volume
                FROM india.prices
                ORDER BY symbol, date
                """
            ),
            connection,
        )
    excluded = get_etf_excluded_symbols()
    return frame[~frame["symbol"].isin(excluded)].reset_index(drop=True)


def compute_css_alerts(min_turnover: float = MIN_TURNOVER) -> list[dict]:
    """Evaluate the updated CSS rule against every locally stored cash candle."""
    frame = _load_all_prices()
    alerts: list[dict] = []
    for symbol, group in frame.groupby("symbol"):
        group = group.sort_values("date").reset_index(drop=True)
        # The trend condition is close > SMA100 OR close > SMA200.  The
        # SMA100 branch must remain valid for a symbol with 100-199 bars.
        if len(group) < 105:
            continue

        close, high, low, volume = group["close"], group["high"], group["low"], group["volume"]
        sma20 = close.rolling(20).mean()
        sma50 = close.rolling(50).mean()
        sma100 = close.rolling(100).mean()
        sma200 = close.rolling(200).mean()
        turnover = volume * close
        turnover_sma100 = turnover.rolling(100).mean()
        turnover_sma20 = turnover.rolling(20).mean()
        atr1 = _atr(group, 1)
        atr5 = _atr(group, 5)
        atr20 = _atr(group, 20)
        atr50 = _atr(group, 50)
        rsi7 = _wilder_rsi(close, 7)
        index = -1

        if any(
            pd.isna(series.iloc[index])
            for series in [sma20, sma50, sma100, turnover_sma100, turnover_sma20, atr5, atr20, atr50, rsi7]
        ):
            continue
        if not (turnover_sma100.iloc[index] > min_turnover and turnover_sma20.iloc[index] > min_turnover):
            continue

        downtrend_streak = (sma20 < sma50).tail(20).sum() >= 20
        sma50_falling_streak = (sma50 < sma50.shift(1)).tail(20).sum() >= 20
        hard_downtrend = (
            downtrend_streak
            and sma50_falling_streak
            and close.iloc[index] < sma50.iloc[index] - atr50.iloc[index]
            and close.iloc[index] < sma50.iloc[index]
        )
        if hard_downtrend:
            continue

        if not (close.iloc[index] > sma100.iloc[index] or close.iloc[index] > sma200.iloc[index]):
            continue

        tight_range = (
            atr1.iloc[index] < 0.5 * atr50.iloc[index]
            or atr1.iloc[index] < 0.5 * atr20.iloc[index]
            or atr1.iloc[index] < 0.5 * atr5.iloc[index]
        )
        inside_previous_range = close.iloc[index] < high.iloc[index - 1] and close.iloc[index] > low.iloc[index - 1]
        contained_range = inside_previous_range and (
            atr1.iloc[index] < 0.75 * atr50.iloc[index]
            or atr1.iloc[index] < 0.75 * atr20.iloc[index]
            or atr1.iloc[index] < 0.75 * atr5.iloc[index]
        )
        if not (tight_range or contained_range):
            continue

        extension_ok = (
            (close.iloc[index] - sma50.iloc[index]) / atr50.iloc[index] < 2.5
            or (close.iloc[index] - sma20.iloc[index]) / atr20.iloc[index] < 2.5
        )
        if not extension_ok or not rsi7.iloc[index - 1] < 60:
            continue

        as_of = group.iloc[index]["date"]
        alerts.append(
            {
                "symbol": symbol,
                "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
                "close": round(float(close.iloc[index]), 2),
                "rsi7_yesterday": round(float(rsi7.iloc[index - 1]), 2),
                "turnover_cr": round(float(turnover_sma20.iloc[index]) / 1e7, 1),
            }
        )
    return alerts


def upsert_css_alert(alert: dict) -> None:
    statement = pg_insert(CssAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=CSS_ENGINE_VERSION,
        close=alert["close"],
        rsi7_yesterday=alert["rsi7_yesterday"],
        turnover_cr=alert["turnover_cr"],
    )
    statement = statement.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": statement.excluded.computed_at,
            "engine_version": statement.excluded.engine_version,
            "close": statement.excluded.close,
            "rsi7_yesterday": statement.excluded.rsi7_yesterday,
            "turnover_cr": statement.excluded.turnover_cr,
        },
    )
    with engine.begin() as connection:
        connection.execute(statement)


def run_css_scan() -> dict:
    started_at = time.time()
    alerts = compute_css_alerts()
    succeeded = failed = 0
    for alert in alerts:
        try:
            upsert_css_alert(alert)
            succeeded += 1
        except Exception:
            logger.exception("updated CSS upsert failed for %s", alert.get("symbol"))
            failed += 1
    elapsed = round(time.time() - started_at, 1)
    summary = {"qualifying": len(alerts), "ok": succeeded, "failed": failed, "elapsed_sec": elapsed}
    logger.info("updated CSS scan complete: %s", summary)
    return summary


def get_css_page(as_of_date: date | None = None) -> dict:
    with engine.connect() as connection:
        dates = connection.execute(
            text("SELECT DISTINCT as_of_date FROM india.css_alerts ORDER BY as_of_date")
        ).scalars().all()
    if not dates:
        return {"as_of_date": None, "available_dates": [], "rows": []}

    selected = as_of_date if as_of_date in dates else dates[-1]
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT symbol, close, rsi7_yesterday, turnover_cr
                FROM india.css_alerts
                WHERE as_of_date = :as_of_date
                ORDER BY turnover_cr DESC, symbol ASC
                """
            ),
            {"as_of_date": selected},
        ).mappings().all()
    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [item.isoformat() for item in dates],
        "rows": [dict(row) for row in rows],
    }
