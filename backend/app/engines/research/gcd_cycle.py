"""Transparent, candle-backed GCD/seasonal-cycle research.

This is deliberately a research engine, not a signal engine.  Every score is
derived from JOVADO's locally stored, dated daily OHLCV rows.  A temporary
low/high breach is recorded as ``CYCLE_STRESS`` and is never an automatic
invalidation: the final outcome and recovery are reported separately.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import median

import pandas as pd
from sqlalchemy import text

from app.db.base import engine
from app.engines.indicators.obv import obv as compute_obv
from app.engines.indicators.rsi import rsi as wilder_rsi
from app.engines.research.fo_data import get_futures_oi_buildup
from app.engines.research.stock_profile import load_price_history, resample_ohlcv

WINDOW_SESSIONS = 15
STEP_SESSIONS = 5
MIN_SAMPLE_YEARS = 4
MIN_WIN_RATE = 60.0
# The review chart needs enough preceding data to initialise a standard
# weekly RSI(14), while its initial viewport remains focused on the cycle.
# The frontend opens around 20 sessions either side of entry/exit and lets
# the user scroll into this verified prior context when needed.
REVIEW_CONTEXT_BEFORE_SESSIONS = 80
REVIEW_CONTEXT_AFTER_SESSIONS = 20
DECISION_LOOKBACK_SESSIONS = 20


def _json_safe(value: object) -> object:
    """Convert calendar values before placing cycle evidence in JSONB.

    Annual GCD evidence deliberately retains the real entry/exit dates while
    calculating.  PostgreSQL JSONB cannot serialize Python ``date`` objects,
    so persist an ISO value at this explicit boundary rather than dropping any
    historical evidence from the Radar.
    """
    if isinstance(value, (date, datetime, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [_json_safe(item) for item in value]
    return value


def _safe_date(year: int, month: int, day: int) -> date:
    """Keeps Feb-29 anchors usable during non-leap years."""
    try:
        return date(year, month, day)
    except ValueError:
        return date(year, month, 28)


def _history(symbol: str) -> pd.DataFrame:
    data = load_price_history(symbol)
    if data.empty:
        return data
    data = data.copy()
    data["DATE"] = pd.to_datetime(data["DATE"])
    for field in ("open", "high", "low", "close", "volume"):
        data[field] = pd.to_numeric(data[field], errors="coerce")
    return data.dropna(subset=["DATE", "open", "high", "low", "close"]).reset_index(drop=True)


def _window_for_year(group: pd.DataFrame, year: int, month: int, day: int) -> tuple[dict | None, str | None]:
    """Return one verified cycle window or a human-readable coverage reason."""
    group = group.reset_index(drop=True)
    anchor = pd.Timestamp(_safe_date(year, month, day))
    pos = int(group["DATE"].searchsorted(anchor, side="left"))
    anchor_label = anchor.strftime("%d-%m-%Y")
    if pos >= len(group):
        return None, f"No stored daily candle exists on or after {anchor_label}."

    entry = group.iloc[pos]
    entry_date = entry["DATE"]
    if (entry_date - anchor).days > 3:
        return None, (
            f"The first stored candle after {anchor_label} is {entry_date.strftime('%d-%m-%Y')}, "
            "which is more than 3 calendar days later."
        )
    if pos + WINDOW_SESSIONS - 1 >= len(group):
        return None, f"There are fewer than {WINDOW_SESSIONS} stored daily candles after {entry_date.strftime('%d-%m-%Y')}."

    exit_row = group.iloc[pos + WINDOW_SESSIONS - 1]
    window = group.iloc[pos : pos + WINDOW_SESSIONS]
    return {
        "year": year,
        "entry_date": entry_date.date(),
        "exit_date": exit_row["DATE"].date(),
        "entry_open": float(entry["open"]),
        "entry_low": float(entry["low"]),
        "entry_high": float(entry["high"]),
        "entry_close": float(entry["close"]),
        "exit_close": float(exit_row["close"]),
        "min_low": float(window["low"].min()),
        "max_high": float(window["high"].max()),
        "window_start_index": int(pos),
        "window_end_index": int(pos + WINDOW_SESSIONS - 1),
    }, None


def _annual_windows(history: pd.DataFrame, month: int, day: int) -> tuple[list[dict], list[dict]]:
    """Find each year's first trading session at/after a calendar anchor.

    The three-session tolerance prevents a weekend/holiday from creating a
    fictitious date while avoiding a silent move into an unrelated period.
    """
    windows: list[dict] = []
    unavailable_years: list[dict] = []
    for year, group in history.groupby(history["DATE"].dt.year, sort=True):
        window, reason = _window_for_year(group, int(year), month, day)
        if window:
            windows.append(window)
        else:
            unavailable_years.append({"year": int(year), "reason": reason})
    return windows, unavailable_years


def _outcome(window: dict, direction: str) -> dict:
    entry = window["entry_close"]
    raw_return = ((window["exit_close"] / entry) - 1) * 100 if entry else 0.0
    intended_return = raw_return if direction == "bullish" else -raw_return
    # Stress is factual price behaviour, not an inferred stop-loss.  A
    # bullish cycle stresses only if it breaches entry-day low; a bearish
    # cycle stresses only if it breaches entry-day high.
    if direction == "bullish":
        adverse = ((window["min_low"] / entry) - 1) * 100 if entry else 0.0
        stressed = window["min_low"] < window["entry_low"]
    else:
        adverse = ((entry / window["max_high"]) - 1) * 100 if window["max_high"] else 0.0
        stressed = window["max_high"] > window["entry_high"]
    positive = intended_return > 0
    if positive and stressed:
        state = "RECOVERED"
    elif positive:
        state = "CLEAN"
    else:
        state = "FAILED"
    return {
        **window,
        "return_pct": round(raw_return, 2),
        "intended_return_pct": round(intended_return, 2),
        "maximum_adverse_pct": round(adverse, 2),
        "cycle_stress": bool(stressed),
        "outcome": state,
    }


def _reference_anchors(history: pd.DataFrame) -> list[tuple[int, int]]:
    """Build a stable calendar grid from the most complete stored year."""
    by_year = history.groupby(history["DATE"].dt.year).size()
    if by_year.empty:
        return []
    reference_year = int(by_year.idxmax())
    reference = history[history["DATE"].dt.year == reference_year].reset_index(drop=True)
    return [(int(row["DATE"].month), int(row["DATE"].day)) for _, row in reference.iloc[::STEP_SESSIONS].iterrows()]


def _cycle_state(month: int, day: int, as_of: date) -> tuple[str, int]:
    """Calendar state only; exact per-year trading dates are in annual rows."""
    start = _safe_date(as_of.year, month, day)
    end = start + timedelta(days=WINDOW_SESSIONS + 8)
    if start <= as_of <= end:
        return "ACTIVE", 0
    if as_of < start:
        return "UPCOMING", (start - as_of).days
    next_start = _safe_date(as_of.year + 1, month, day)
    return "UPCOMING", (next_start - as_of).days


def _cycle_key(month: int, day: int, direction: str) -> str:
    return f"{month:02d}{day:02d}-{direction}"


def _month_audit(history: pd.DataFrame, months: list[int]) -> list[dict]:
    """Independent full-month seasonality audit for the cycle's months.

    This is displayed beside a selected cycle but never contributes to the
    cycle-window score, preventing circular selection/confirmation.
    """
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    out = []
    for month in months:
        returns: list[float] = []
        for _, group in history[history["DATE"].dt.month == month].groupby(history["DATE"].dt.year):
            group = group.sort_values("DATE")
            if len(group) < 2 or not float(group.iloc[0]["open"]):
                continue
            returns.append((float(group.iloc[-1]["close"]) / float(group.iloc[0]["open"]) - 1) * 100)
        if not returns:
            continue
        positive = sum(value > 0 for value in returns)
        negative = sum(value <= 0 for value in returns)
        out.append({
            "month": month,
            "month_name": names[month - 1],
            "years": len(returns),
            "positive_years": positive,
            "negative_years": negative,
            "average_return_pct": round(sum(returns) / len(returns), 2),
            "median_return_pct": round(float(median(returns)), 2),
            "best_return_pct": round(max(returns), 2),
            "worst_return_pct": round(min(returns), 2),
            "win_rate_pct": round(positive / len(returns) * 100, 1),
        })
    return out


def _seasonality_confirmation(history: pd.DataFrame, cycle: dict) -> dict:
    start = date.fromisoformat(cycle["anchor_date"])
    end = start + timedelta(days=WINDOW_SESSIONS + 8)
    months = list(range(start.month, end.month + 1)) if end.year == start.year else list(range(start.month, 13)) + list(range(1, end.month + 1))
    months = sorted(set(months))
    rows = _month_audit(history, months)
    if not rows:
        return {"status": "INSUFFICIENT", "months": [], "summary": "No full-month history is available for this cycle window."}
    direction = cycle["direction"]
    aligned = [row for row in rows if (row["average_return_pct"] > 0 and direction == "bullish") or (row["average_return_pct"] < 0 and direction == "bearish")]
    status = "ALIGNED" if len(aligned) == len(rows) else "PARTIAL" if aligned else "CONFLICTING"
    return {
        "status": status,
        "months": rows,
        "summary": f"{len(aligned)} of {len(rows)} full-month seasonal reads align with this {direction} cycle. This is independent confirmation, not part of the cycle score.",
    }


def _number(value: object | None, digits: int = 2) -> float | None:
    """Round finite numeric values for the API without leaking pandas types."""
    if value is None or pd.isna(value):
        return None
    return round(float(value), digits)


def _rsi_band(value: float | None) -> str:
    if value is None:
        return "UNAVAILABLE"
    if value >= 60:
        return "STRENGTH_BAND"
    if value >= 40:
        return "SUPPORT_TO_STRENGTH"
    return "BELOW_SUPPORT"


def _trend_alignment(direction: str, trend: str | None, rsi14: float | None) -> str:
    """A transparent current-context label; never used in the cycle score."""
    if trend is None or rsi14 is None:
        return "UNAVAILABLE"
    if direction == "bullish":
        if trend == "UP" and rsi14 >= 40:
            return "ALIGNED"
        if trend == "DOWN" and rsi14 < 40:
            return "CONFLICTING"
    else:
        if trend == "DOWN" and rsi14 <= 60:
            return "ALIGNED"
        if trend == "UP" and rsi14 > 60:
            return "CONFLICTING"
    return "MIXED"


def _timeframe_technical(frame: pd.DataFrame, direction: str) -> dict:
    if len(frame) < 50:
        return {
            "status": "INSUFFICIENT_HISTORY",
            "close": _number(frame["close"].iloc[-1]) if len(frame) else None,
            "rsi14": None,
            "rsi_band": "UNAVAILABLE",
            "ma20": None,
            "ma50": None,
            "trend": None,
            "cycle_alignment": "UNAVAILABLE",
        }
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma20 = close.rolling(20).mean().iloc[-1]
    ma50 = close.rolling(50).mean().iloc[-1]
    rsi14 = wilder_rsi(close).iloc[-1]
    last = close.iloc[-1]
    if pd.isna(ma20) or pd.isna(ma50) or pd.isna(last):
        trend = None
    elif last > ma50 and ma20 > ma50:
        trend = "UP"
    elif last < ma50 and ma20 < ma50:
        trend = "DOWN"
    else:
        trend = "SIDEWAYS"
    rsi_value = _number(rsi14, 1)
    return {
        "status": "READY" if rsi_value is not None else "INSUFFICIENT_HISTORY",
        "close": _number(last),
        "rsi14": rsi_value,
        "rsi_band": _rsi_band(rsi_value),
        "ma20": _number(ma20),
        "ma50": _number(ma50),
        "trend": trend,
        "cycle_alignment": _trend_alignment(direction, trend, rsi_value),
    }


def _technical_context(history: pd.DataFrame, direction: str) -> dict:
    """Daily and weekly RSI/MA context using the same local candles as GCD."""
    weekly = resample_ohlcv(history, "W-FRI")
    return {
        "data_as_of": history.iloc[-1]["DATE"].date().isoformat(),
        "daily": _timeframe_technical(history, direction),
        "weekly": _timeframe_technical(weekly, direction),
        "note": "Technical context is separate from the historical GCD cycle score.",
    }


def _pre_cycle_delivery_context(history: pd.DataFrame, cycle: dict | None, delivery_rows: pd.DataFrame) -> dict:
    """Measure whether delivery was building *before* the relevant cycle.

    This is deliberately a separate confirmation.  It never changes the
    historical GCD win rate or turns a cycle into an order.  Far-away calendar
    windows are marked as not yet relevant instead of inventing a verdict from
    an unrelated recent fortnight.
    """
    if cycle is None:
        return {
            "status": "NOT_REQUESTED", "signal": "UNAVAILABLE", "reason": "No cycle window was selected.",
            "avg_5d_pct": None, "avg_15d_pct": None, "avg_20d_pct": None,
            "five_vs_20d": None, "fifteen_vs_20d": None, "above_baseline_days_15": None,
        }
    state = str(cycle.get("state") or "UPCOMING")
    days_to_window = int(cycle.get("days_to_window") or 0)
    if state == "UPCOMING" and days_to_window > 20:
        return {
            "status": "NOT_YET_RELEVANT", "signal": "WAIT", "reason": "The cycle is more than 20 calendar days away, so pre-cycle delivery is not evaluated yet.",
            "avg_5d_pct": None, "avg_15d_pct": None, "avg_20d_pct": None,
            "five_vs_20d": None, "fifteen_vs_20d": None, "above_baseline_days_15": None,
        }
    if len(delivery_rows) < 20:
        return {
            "status": "UNAVAILABLE", "signal": "UNAVAILABLE", "reason": "At least 20 delivery observations are needed for a pre-cycle baseline.",
            "avg_5d_pct": None, "avg_15d_pct": None, "avg_20d_pct": None,
            "five_vs_20d": None, "fifteen_vs_20d": None, "above_baseline_days_15": None,
        }
    trailing = delivery_rows.tail(20).copy()
    avg_5d = float(trailing["deliv_pct"].tail(5).mean())
    avg_15d = float(trailing["deliv_pct"].tail(15).mean())
    avg_20d = float(trailing["deliv_pct"].mean())
    five_ratio = avg_5d / avg_20d if avg_20d > 0 else None
    fifteen_ratio = avg_15d / avg_20d if avg_20d > 0 else None
    above_days = int((trailing["deliv_pct"].tail(15) >= avg_20d).sum())
    if (five_ratio or 0) >= 1.05 and (fifteen_ratio or 0) >= 1.02 and above_days >= 8:
        signal = "BUILDING"
    elif (five_ratio or 0) <= 0.95 and (fifteen_ratio or 0) <= 0.98:
        signal = "FADING"
    else:
        signal = "NEUTRAL"
    return {
        "status": "ACTIVE_WINDOW" if state == "ACTIVE" else "PRE_CYCLE_WINDOW",
        "signal": signal,
        "reason": "5D and 15D delivery are compared with the stock's own 20D delivery baseline; this is confirmation only, not an entry signal.",
        "avg_5d_pct": _number(avg_5d, 1),
        "avg_15d_pct": _number(avg_15d, 1),
        "avg_20d_pct": _number(avg_20d, 1),
        "five_vs_20d": _number(five_ratio, 2),
        "fifteen_vs_20d": _number(fifteen_ratio, 2),
        "above_baseline_days_15": above_days,
    }


def _participation_context(history: pd.DataFrame, cycle: dict | None = None) -> dict:
    """Delivery, volume and liquidity from the imported daily NSE rows.

    A stock's delivery percentage is compared with its own normal rather
    than a cross-stock threshold.  Liquidity is reported as turnover, not a
    subjective liquid/illiquid rating.
    """
    recent = history.tail(DECISION_LOOKBACK_SESSIONS + 1).copy()
    last = recent.iloc[-1]
    baseline = recent.iloc[:-1]
    current_volume = _number(last.get("volume"), 0)
    avg_volume = _number(baseline["volume"].mean(), 0) if len(baseline) else None
    volume_ratio = _number(float(current_volume) / float(avg_volume), 2) if current_volume is not None and avg_volume else None
    last_volume = float(last["volume"]) if pd.notna(last.get("volume")) else 0.0
    current_turnover = _number(float(last["close"]) * last_volume, 0)
    avg_turnover = _number((baseline["close"] * baseline["volume"]).mean(), 0) if len(baseline) else None

    delivery_rows = history.dropna(subset=["deliv_pct"]) if "deliv_pct" in history.columns else pd.DataFrame()
    if len(delivery_rows) == 0:
        delivery = {
            "status": "UNAVAILABLE",
            "data_as_of": None,
            "today_pct": None,
            "avg_5d_pct": None,
            "avg_15d_pct": None,
            "avg_20d_pct": None,
            "vs_own_20d": None,
            "trend": "UNAVAILABLE",
            "reason": "No imported NSE delivery percentage is stored for this symbol.",
        }
    else:
        current = float(delivery_rows["deliv_pct"].iloc[-1])
        avg_5d = float(delivery_rows["deliv_pct"].tail(5).mean())
        avg_15d = float(delivery_rows["deliv_pct"].tail(15).mean())
        avg_20d = float(delivery_rows["deliv_pct"].tail(20).mean())
        if len(delivery_rows) < 20:
            trend = "INSUFFICIENT_HISTORY"
        elif avg_5d > avg_20d * 1.05:
            trend = "RISING"
        elif avg_5d < avg_20d * 0.95:
            trend = "FALLING"
        else:
            trend = "STABLE"
        delivery = {
            "status": "READY",
            "data_as_of": delivery_rows["DATE"].iloc[-1].date().isoformat(),
            "today_pct": _number(current, 1),
            "avg_5d_pct": _number(avg_5d, 1),
            "avg_15d_pct": _number(avg_15d, 1),
            "avg_20d_pct": _number(avg_20d, 1),
            "vs_own_20d": _number(current / avg_20d, 2) if avg_20d > 0 else None,
            "trend": trend,
            "reason": None,
        }

    change_pct = None
    if len(history) >= 2 and float(history["close"].iloc[-2]):
        change_pct = _number((float(history["close"].iloc[-1]) / float(history["close"].iloc[-2]) - 1) * 100)
    obv_rows = history.tail(DECISION_LOOKBACK_SESSIONS + 1).copy()
    obv_rows["volume"] = pd.to_numeric(obv_rows["volume"], errors="coerce").fillna(0)
    obv_series = compute_obv(obv_rows[["close", "volume"]]) if len(obv_rows) >= 2 else pd.Series(dtype=float)
    price_change_20d = None
    obv_change = None
    if len(obv_rows) >= 2 and float(obv_rows["close"].iloc[0]):
        price_change_20d = _number((float(obv_rows["close"].iloc[-1]) / float(obv_rows["close"].iloc[0]) - 1) * 100)
    if len(obv_series) >= 2:
        obv_change = float(obv_series.iloc[-1] - obv_series.iloc[0])
    if obv_change is None:
        obv_trend = "UNAVAILABLE"
    elif obv_change > 0:
        obv_trend = "RISING"
    elif obv_change < 0:
        obv_trend = "FALLING"
    else:
        obv_trend = "FLAT"
    divergence = "NONE"
    if price_change_20d is not None and obv_change is not None:
        if price_change_20d <= 0 and obv_change > 0:
            divergence = "BULLISH"
        elif price_change_20d > 0 and obv_change < 0:
            divergence = "BEARISH"

    delivery_supportive = delivery["trend"] == "RISING" or (delivery["vs_own_20d"] or 0) >= 1.10
    volume_supportive = (volume_ratio or 0) >= 0.80
    price_up = float(last["close"]) >= float(last["open"])
    if price_up and delivery_supportive and volume_supportive:
        reaction = "ACCUMULATION"
    elif not price_up and delivery_supportive and volume_supportive:
        reaction = "DISTRIBUTION"
    else:
        reaction = "NEUTRAL"

    return {
        "delivery": delivery,
        "pre_cycle_delivery": _pre_cycle_delivery_context(history, cycle, delivery_rows),
        "volume": {
            "status": "READY" if current_volume is not None and avg_volume is not None else "UNAVAILABLE",
            "today": current_volume,
            "avg_20d": avg_volume,
            "vs_own_20d": volume_ratio,
            "day_change_pct": change_pct,
        },
        "liquidity": {
            "status": "READY" if current_turnover is not None and avg_turnover is not None else "UNAVAILABLE",
            "today_turnover": current_turnover,
            "avg_turnover_20d": avg_turnover,
            "note": "Turnover is shown as a liquidity reference; no universal liquidity threshold is assumed.",
        },
        "obv": {
            "status": "READY" if len(obv_series) >= 2 else "UNAVAILABLE",
            "trend": obv_trend,
            "divergence": divergence,
            "price_change_20d_pct": price_change_20d,
        },
        "reaction": {
            "status": "READY" if current_volume is not None else "UNAVAILABLE",
            "label": reaction,
            "note": "Accumulation/distribution is a daily participation read, not a trade instruction.",
        },
    }


def _cached_index_series(index_name: str) -> pd.Series:
    """Read only already-stored official index closes; GCD never downloads on open."""
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT date, value FROM india.index_value_history WHERE index_name=:index_name ORDER BY date"),
                {"index_name": index_name},
            ).fetchall()
    except Exception:
        return pd.Series(dtype=float)
    if not rows:
        return pd.Series(dtype=float)
    return pd.Series(
        [float(row.value) for row in rows],
        index=pd.to_datetime([row.date for row in rows]),
        dtype=float,
    )


def _relative_to_index(history: pd.DataFrame, index_name: str) -> dict:
    benchmark = _cached_index_series(index_name)
    stock = pd.Series(history["close"].astype(float).to_list(), index=pd.to_datetime(history["DATE"]), dtype=float)
    joined = pd.concat({"stock": stock, "benchmark": benchmark}, axis=1, join="inner").dropna().tail(DECISION_LOOKBACK_SESSIONS + 1)
    if len(joined) < 6:
        return {"status": "UNAVAILABLE", "index_name": index_name, "sessions": 0, "stock_return_pct": None, "index_return_pct": None, "outperformance_pct": None}
    stock_return = (joined["stock"].iloc[-1] / joined["stock"].iloc[0] - 1) * 100
    index_return = (joined["benchmark"].iloc[-1] / joined["benchmark"].iloc[0] - 1) * 100
    return {
        "status": "READY",
        "index_name": index_name,
        "sessions": len(joined) - 1,
        "stock_return_pct": _number(stock_return),
        "index_return_pct": _number(index_return),
        "outperformance_pct": _number(stock_return - index_return),
    }


def _sector_context(symbol: str, history: pd.DataFrame) -> dict:
    """Local sector membership plus already-cached official benchmark strength."""
    sector = industry = None
    sector_index = None
    try:
        with engine.connect() as connection:
            identity = connection.execute(
                text("SELECT sector, industry FROM india.sectors WHERE symbol=:symbol"),
                {"symbol": symbol},
            ).mappings().first()
            membership = connection.execute(
                text(
                    "SELECT ic.index_name FROM india.index_constituents ic "
                    "JOIN india.indices i ON i.index_name=ic.index_name "
                    "WHERE ic.symbol=:symbol AND i.category='Sector' ORDER BY ic.index_name LIMIT 1"
                ),
                {"symbol": symbol},
            ).scalar()
        if identity:
            sector = identity.get("sector")
            industry = identity.get("industry")
        sector_index = str(membership) if membership else None
    except Exception:
        pass
    nifty = _relative_to_index(history, "Nifty 50")
    sector_relative = _relative_to_index(history, sector_index) if sector_index else {
        "status": "UNAVAILABLE", "index_name": None, "sessions": 0, "stock_return_pct": None, "index_return_pct": None, "outperformance_pct": None,
    }
    return {
        "sector": sector,
        "industry": industry,
        "nifty_relative": nifty,
        "sector_relative": sector_relative,
        "note": "Relative strength uses only locally cached official index closes; unavailable means that benchmark has not been stored yet.",
    }


def _fo_context(symbol: str) -> dict:
    try:
        result = get_futures_oi_buildup(symbol)
    except Exception:
        result = {"available": False}
    if not result.get("available"):
        return {
            "status": "UNAVAILABLE",
            "signal": None,
            "interpretation": "F&O context is not available for this symbol in the locally stored futures data.",
            "price_change_pct": None,
            "oi_change_pct": None,
            "as_of": None,
        }
    return {
        "status": "READY",
        "signal": result.get("signal"),
        "interpretation": result.get("interpretation"),
        "price_change_pct": result.get("price_change_pct"),
        "oi_change_pct": result.get("oi_change_pct"),
        "as_of": None,
    }


def _decision_plan(cycle: dict, technical: dict) -> dict:
    """Readable review steps, deliberately not entry/exit orders or targets."""
    bullish = cycle["direction"] == "bullish"
    daily = technical["daily"]
    state = cycle["state"]
    if state == "ACTIVE":
        posture = "ACTIVE_REVIEW"
        summary = "The seasonal window is active. Use the technical and participation evidence below before making a discretionary decision."
    else:
        posture = "PREPARE"
        summary = f"The next calendar window is in {cycle['days_to_window']} day(s). Prepare a watchlist; it is not an entry signal."
    if bullish:
        entry = "Review a long setup only when Daily RSI is holding the 40 support area and price structure is not below the 50-day average."
        hold = "Continue reviewing while the Daily/Weekly trend remains constructive; a temporary cycle stress is a review event, not an automatic exit."
        exit = f"Re-assess at the historical {cycle['window_sessions']}-session cycle boundary. It is a timing review, not a price target."
    else:
        entry = "Review a bearish setup only when Daily RSI is failing below the 60 strength area and price structure is not above the 50-day average."
        hold = "Continue reviewing while Daily/Weekly weakness remains intact; a temporary opposite move is a review event, not an automatic invalidation."
        exit = f"Re-assess at the historical {cycle['window_sessions']}-session cycle boundary. It is a timing review, not a price target."
    return {
        "posture": posture,
        "summary": summary,
        "technical_alignment": daily["cycle_alignment"],
        "entry_review": entry,
        "hold_review": hold,
        "exit_review": exit,
        "note": "This is a research checklist based on stored data, not an automatic buy, sell or holding instruction.",
    }


def _decision_context(symbol: str, history: pd.DataFrame, cycle: dict) -> dict:
    technical = _technical_context(history, cycle["direction"])
    return {
        "plan": _decision_plan(cycle, technical),
        "technical": technical,
        "sector": _sector_context(symbol, history),
        "participation": _participation_context(history, cycle),
        "fno": _fo_context(symbol),
    }


def _review_candles(history: pd.DataFrame, annual: dict) -> list[dict]:
    # ``window_*_index`` belongs to one year-group inside ``_annual_windows``.
    # It must never be used against the complete multi-year history here: doing
    # so can make a 2024 review render candles from 2020. Resolve the exact
    # stored entry/exit dates in the complete history instead.
    entry_date = pd.Timestamp(annual["entry_date"])
    exit_date = pd.Timestamp(annual["exit_date"])
    entry_index = int(history["DATE"].searchsorted(entry_date, side="left"))
    exit_index = int(history["DATE"].searchsorted(exit_date, side="right") - 1)
    if entry_index >= len(history) or exit_index < entry_index:
        return []
    if history.iloc[entry_index]["DATE"].date() != annual["entry_date"] or history.iloc[exit_index]["DATE"].date() != annual["exit_date"]:
        return []
    start = max(0, entry_index - REVIEW_CONTEXT_BEFORE_SESSIONS)
    end = min(len(history), exit_index + REVIEW_CONTEXT_AFTER_SESSIONS + 1)
    out = []
    for _, row in history.iloc[start:end].iterrows():
        out.append({
            "date": row["DATE"].date().isoformat(),
            "open": round(float(row["open"]), 2),
            "high": round(float(row["high"]), 2),
            "low": round(float(row["low"]), 2),
            "close": round(float(row["close"]), 2),
            "volume": int(row["volume"]) if pd.notna(row["volume"]) else None,
        })
    return out


def _cycle_candidates_from_history(history: pd.DataFrame, *, near_horizon_days: int | None = None) -> list[dict]:
    """Return the evidence-gated cycle windows for one already-loaded history.

    This intentionally contains *only* historical-window evidence. Current
    seasonality, RSI/MA structure and participation are assembled separately
    for the detail view and the Cycle Radar. They must never silently alter
    the GCD score itself.
    """
    if history.empty:
        return []
    as_of = history.iloc[-1]["DATE"].date()
    candidates: list[dict] = []
    for month, day in _reference_anchors(history):
        state, days_to_window = _cycle_state(month, day, as_of)
        # The Explorer evaluates every historical anchor.  The all-stock
        # Radar only needs anchors that are active or near-term, so it avoids
        # needlessly re-scoring the rest of the calendar for every symbol.
        if near_horizon_days is not None and state != "ACTIVE" and days_to_window > near_horizon_days:
            continue
        windows, unavailable_years = _annual_windows(history, month, day)
        if len(windows) < MIN_SAMPLE_YEARS:
            continue
        for direction in ("bullish", "bearish"):
            annual = [_outcome(window, direction) for window in windows]
            wins = sum(item["intended_return_pct"] > 0 for item in annual)
            win_rate = wins / len(annual) * 100
            if win_rate < MIN_WIN_RATE:
                continue
            median_return = float(median(item["intended_return_pct"] for item in annual))
            # Transparently simple ranking: evidence (win rate/sample) first,
            # typical return second. No live price/RSI/seasonality inputs.
            score = round(win_rate * 0.55 + min(20.0, max(0.0, median_return)) * 1.5 + min(10.0, len(annual)), 1)
            candidates.append({
                "cycle_id": _cycle_key(month, day, direction),
                "direction": direction,
                "anchor_date": _safe_date(as_of.year, month, day).isoformat(),
                "calendar_anchor": f"{month:02d}-{day:02d}",
                "window_sessions": WINDOW_SESSIONS,
                "state": state,
                "days_to_window": days_to_window,
                "sample_years": len(annual),
                "win_rate_pct": round(win_rate, 1),
                "median_return_pct": round(median_return, 2),
                "average_return_pct": round(sum(item["intended_return_pct"] for item in annual) / len(annual), 2),
                "recovered_years": sum(item["outcome"] == "RECOVERED" for item in annual),
                "clean_years": sum(item["outcome"] == "CLEAN" for item in annual),
                "failed_years": sum(item["outcome"] == "FAILED" for item in annual),
                "score": score,
                "annual_results": annual,
                "unavailable_years": unavailable_years,
            })
    return candidates


def build_gcd_cycle_radar_candidates(symbol: str, history: pd.DataFrame, *, horizon_days: int = 366) -> list[dict]:
    """Return the strongest evidence-backed Radar candidate for each month/side.

    Radar is a calendar research queue, not a trade engine.  Keeping the best
    bullish and bearish window for every calendar month lets a user browse a
    genuine annual calendar without filling the queue with every five-session
    anchor.  Current technical and seasonality context remains separate from
    the historical GCD score.
    """
    if len(history) < 260:
        return []
    eligible = [
        cycle for cycle in _cycle_candidates_from_history(history, near_horizon_days=horizon_days)
        if cycle["state"] == "ACTIVE" or cycle["days_to_window"] <= horizon_days
    ]
    if not eligible:
        return []

    # Several five-session anchors can fall in the same month.  Retain the
    # best historical record for each calendar month and direction before
    # calculating current context, which keeps the after-market batch bounded.
    selected: dict[tuple[int, str], dict] = {}
    for cycle in eligible:
        key = (int(cycle["calendar_anchor"].split("-", 1)[0]), str(cycle["direction"]))
        current = selected.get(key)
        if current is None or (
            cycle["score"], cycle["win_rate_pct"], cycle["sample_years"], cycle["median_return_pct"], -cycle["days_to_window"]
        ) > (
            current["score"], current["win_rate_pct"], current["sample_years"], current["median_return_pct"], -current["days_to_window"]
        ):
            selected[key] = cycle

    stage_order = {"READY_FOR_REVIEW": 0, "WATCH_CLOSELY": 1, "CYCLE_ONLY": 2}
    rows: list[dict] = []
    technical_by_direction = {
        direction: _technical_context(history, direction)
        for direction in ("bullish", "bearish")
        if any(cycle["direction"] == direction for cycle in selected.values())
    }
    for cycle in selected.values():
        seasonality = _seasonality_confirmation(history, cycle)
        technical = technical_by_direction[cycle["direction"]]
        daily_alignment = technical["daily"]["cycle_alignment"]
        weekly_alignment = technical["weekly"]["cycle_alignment"]
        technical_aligned = sum(value == "ALIGNED" for value in (daily_alignment, weekly_alignment))
        technical_conflicting = any(value == "CONFLICTING" for value in (daily_alignment, weekly_alignment))
        if seasonality["status"] == "ALIGNED" and technical_aligned == 2:
            stage = "READY_FOR_REVIEW"
        elif seasonality["status"] == "ALIGNED" or technical_aligned > 0:
            stage = "WATCH_CLOSELY"
        else:
            stage = "CYCLE_ONLY"

        # Ranking is intentionally presented as a queue priority, not a new
        # trading score. It makes the why-visible order readable: historical
        # evidence first, then independent current-context confirmations.
        priority = cycle["score"]
        priority += 12 if seasonality["status"] == "ALIGNED" else 4 if seasonality["status"] == "PARTIAL" else 0
        priority += technical_aligned * 6
        priority -= 8 if technical_conflicting else 0
        # The Radar is calculated once after market and is the source used by
        # the mobile bot. Persist the evidence behind the score as well, so a
        # Telegram detail request can be immediate and never needs to rerun a
        # symbol's historical calculation during a conversation.
        public_cycle = _json_safe(cycle)
        participation = _participation_context(history, cycle)
        rows.append({
            "symbol": symbol,
            "stage": stage,
            "priority": round(priority, 1),
            "cycle": public_cycle,
            "seasonality": {
                "status": seasonality["status"],
                "summary": seasonality["summary"],
                "months": seasonality["months"],
                "all_months": _month_audit(history, list(range(1, 13))),
            },
            "technical": {
                "daily": {
                    "close": technical["daily"]["close"],
                    "rsi14": technical["daily"]["rsi14"],
                    "trend": technical["daily"]["trend"],
                    "cycle_alignment": daily_alignment,
                },
                "weekly": {
                    "close": technical["weekly"]["close"],
                    "rsi14": technical["weekly"]["rsi14"],
                    "trend": technical["weekly"]["trend"],
                    "cycle_alignment": weekly_alignment,
                },
            },
            "participation": {
                "delivery": participation["delivery"],
                "pre_cycle_delivery": participation["pre_cycle_delivery"],
                "volume": participation["volume"],
                "obv": participation["obv"],
                "reaction": participation["reaction"],
            },
        })
    rows.sort(key=lambda item: (
        stage_order[item["stage"]],
        item["cycle"]["state"] != "ACTIVE",
        item["cycle"]["days_to_window"],
        -item["priority"],
    ))
    return rows


def build_gcd_cycle_radar_candidate(symbol: str, history: pd.DataFrame, *, horizon_days: int = 30) -> dict | None:
    """Compatibility helper returning the highest-priority Radar candidate.

    The persisted Radar uses :func:`build_gcd_cycle_radar_candidates` so its
    month chooser has a complete calendar.  Keeping this small helper makes
    the original one-candidate contract safe for any direct callers.
    """
    candidates = build_gcd_cycle_radar_candidates(symbol, history, horizon_days=horizon_days)
    return candidates[0] if candidates else None


def get_gcd_cycle_report(symbol: str, cycle_id: str | None = None, review_year: int | None = None) -> dict:
    symbol = symbol.upper().strip()
    history = _history(symbol)
    if len(history) < 260:
        return {"error": f"GCD needs at least one year of daily candle history for {symbol}."}
    as_of = history.iloc[-1]["DATE"].date()
    candidates = _cycle_candidates_from_history(history)
    if not candidates:
        return {"error": f"No GCD windows meet the minimum {MIN_SAMPLE_YEARS}-year / {MIN_WIN_RATE:.0f}% win-rate evidence gate for {symbol}."}
    candidates.sort(key=lambda item: (item["state"] != "ACTIVE", item["days_to_window"], -item["score"]))
    selected = next((item for item in candidates if item["cycle_id"] == cycle_id), candidates[0])
    annual = selected["annual_results"]
    selected_year = review_year if any(item["year"] == review_year for item in annual) else annual[-1]["year"]
    review = next(item for item in annual if item["year"] == selected_year)
    public_cycles = [{key: value for key, value in item.items() if key not in {"annual_results", "unavailable_years"}} for item in candidates]
    public_annual = [{key: value for key, value in item.items() if not key.startswith("window_") and key not in {"entry_open", "entry_low", "entry_high", "entry_close", "exit_close", "min_low", "max_high"}} for item in annual]
    return {
        "symbol": symbol,
        "data_as_of": as_of.isoformat(),
        "method": {
            "window_sessions": WINDOW_SESSIONS,
            "step_sessions": STEP_SESSIONS,
            "minimum_sample_years": MIN_SAMPLE_YEARS,
            "minimum_win_rate_pct": MIN_WIN_RATE,
            "review_context_before_sessions": REVIEW_CONTEXT_BEFORE_SESSIONS,
            "review_context_after_sessions": REVIEW_CONTEXT_AFTER_SESSIONS,
            "note": "Cycle Stress is observed against the entry-day low/high and never automatically invalidates a cycle.",
        },
        "cycles": public_cycles,
        "selected_cycle": {key: value for key, value in selected.items() if key not in {"annual_results", "unavailable_years"}},
        "annual_results": public_annual,
        "unavailable_years": selected["unavailable_years"],
        "review": {
            "year": selected_year,
            "entry_date": review["entry_date"].isoformat(),
            "exit_date": review["exit_date"].isoformat(),
            "entry_price": review["entry_close"],
            "exit_price": review["exit_close"],
            "outcome": review["outcome"],
            "return_pct": review["return_pct"],
            "maximum_adverse_pct": review["maximum_adverse_pct"],
            "cycle_stress": review["cycle_stress"],
            "candles": _review_candles(history, review),
        },
        "seasonality_confirmation": _seasonality_confirmation(history, selected),
        # Evidence is intentionally returned as separate named sections.  It
        # must not alter ranking or be mistaken for a hidden trading score.
        "decision_context": _decision_context(symbol, history, selected),
    }
