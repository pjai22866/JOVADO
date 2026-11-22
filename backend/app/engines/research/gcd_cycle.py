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
from app.engines.indicators.rsi import rsi as wilder_rsi
from app.engines.research.delivery_snapshot import build_delivery_snapshot
from app.engines.research.fo_data import get_futures_oi_buildup
from app.engines.research.index_participation import get_index_participation_snapshot
from app.engines.research.stock_profile import load_price_history, resample_ohlcv

WINDOW_SESSIONS = 15
STEP_SESSIONS = 5
MIN_SAMPLE_YEARS = 4
MIN_WIN_RATE = 60.0
# Keep the newest completed years out of the discovery score whenever enough
# history exists.  This makes a calendar window prove itself on data that was
# not used to select it, instead of presenting a retrospective fit as a fact.
OUT_OF_SAMPLE_YEARS = 2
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
    # Persist relative positions as factual timing evidence.  They are later
    # summarised only as historical time-to-peak, never converted into a
    # future price target.
    peak_high_session = int(window["high"].reset_index(drop=True).idxmax()) + 1
    trough_low_session = int(window["low"].reset_index(drop=True).idxmin()) + 1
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
        "peak_high_session": peak_high_session,
        "trough_low_session": trough_low_session,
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
        "sessions_to_peak": int(window["peak_high_session"] if direction == "bullish" else window["trough_low_session"]),
        "outcome": state,
    }


def _out_of_sample_validation(annual: list[dict]) -> dict:
    """Separate the newest years from the historical cycle discovery read.

    The cycle remains visible when it has too little independent history; it
    is simply labelled ``UNPROVEN`` rather than being promoted by a fitted
    historical win rate.  No validation field changes the underlying cycle
    score, which remains a transparent historical ranking only.
    """
    ordered = sorted(annual, key=lambda item: int(item["year"]))
    holdout_years = OUT_OF_SAMPLE_YEARS if len(ordered) >= MIN_SAMPLE_YEARS + OUT_OF_SAMPLE_YEARS else 0
    if not holdout_years:
        return {
            "status": "UNPROVEN",
            "training_years": len(ordered),
            "test_years": 0,
            "test_win_rate_pct": None,
            "test_median_return_pct": None,
            "test_average_return_pct": None,
            "test_worst_return_pct": None,
            "reason": f"At least {MIN_SAMPLE_YEARS + OUT_OF_SAMPLE_YEARS} completed cycle years are needed for a separate {OUT_OF_SAMPLE_YEARS}-year validation.",
        }
    test = ordered[-holdout_years:]
    values = [float(item["intended_return_pct"]) for item in test]
    wins = sum(value > 0 for value in values)
    win_rate = wins / len(values) * 100
    median_return = float(median(values))
    # Two positive, held-out years with a positive typical result is an
    # intentionally conservative, readable first validation gate.  A weaker
    # result remains research context and never disappears from history.
    status = "VALIDATED" if win_rate >= 100 and median_return > 0 else "WEAK"
    return {
        "status": status,
        "training_years": len(ordered) - holdout_years,
        "test_years": holdout_years,
        "test_win_rate_pct": round(win_rate, 1),
        "test_median_return_pct": round(median_return, 2),
        "test_average_return_pct": round(sum(values) / len(values), 2),
        "test_worst_return_pct": round(min(values), 2),
        "reason": "The newest completed cycle years were held out from the validation read; this is independent evidence, not a prediction." if status == "VALIDATED" else "The held-out years did not both confirm the historical cycle. Keep this as a review window, not a priority signal.",
    }


def _risk_profile(annual: list[dict]) -> dict:
    """Describe the observed range of historical adverse movement.

    This is deliberately a distribution, not a stop-loss recommendation or a
    volatility target.  It tells the reviewer how variable the same time
    window has actually been in stored history.
    """
    adverse = [abs(float(item["maximum_adverse_pct"])) for item in annual]
    returns = [float(item["intended_return_pct"]) for item in annual]
    time_to_peak = [int(item["sessions_to_peak"]) for item in annual if item.get("sessions_to_peak") is not None]
    median_adverse = float(median(adverse)) if adverse else None
    worst_adverse = max(adverse) if adverse else None
    if worst_adverse is None:
        status = "UNAVAILABLE"
    elif worst_adverse <= 10 and (median_adverse or 0) <= 5:
        status = "CONTAINED"
    elif worst_adverse <= 20:
        status = "VARIABLE"
    else:
        status = "HIGH_VARIATION"
    return {
        "status": status,
        "median_adverse_pct": _number(median_adverse),
        "worst_adverse_pct": _number(worst_adverse),
        "worst_directional_return_pct": _number(min(returns) if returns else None),
        "median_sessions_to_peak": _number(float(median(time_to_peak)) if time_to_peak else None, 1),
        "note": "Historical adverse movement is descriptive only. It is not a stop-loss, target or trade instruction.",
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


def _pre_cycle_delivery_context(cycle: dict | None, snapshot: dict) -> dict:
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
    if snapshot["observations"] < 20 or snapshot["five_vs_20d"] is None or snapshot["fifteen_vs_20d"] is None:
        return {
            "status": "UNAVAILABLE", "signal": "UNAVAILABLE", "reason": "At least 20 delivery observations are needed for a pre-cycle baseline.",
            "avg_5d_pct": None, "avg_15d_pct": None, "avg_20d_pct": None,
            "five_vs_20d": None, "fifteen_vs_20d": None, "above_baseline_days_15": None,
        }
    avg_5d = snapshot["avg_5d_pct"]
    avg_15d = snapshot["avg_15d_pct"]
    avg_20d = snapshot["avg_20d_pct"]
    five_ratio = snapshot["five_vs_20d"]
    fifteen_ratio = snapshot["fifteen_vs_20d"]
    above_days = snapshot["above_baseline_days_15"]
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


def _participation_context(history: pd.DataFrame, cycle: dict | None = None, *, snapshot: dict | None = None) -> dict:
    """Delivery, volume and liquidity from the imported daily NSE rows.

    A stock's delivery percentage is compared with its own normal rather
    than a cross-stock threshold.  Liquidity is reported as turnover, not a
    subjective liquid/illiquid rating.
    """
    snapshot = snapshot if snapshot is not None else build_delivery_snapshot(history)
    current_volume = snapshot["volume"]["today"]
    avg_volume = snapshot["volume"]["avg_20d"]
    volume_ratio = snapshot["volume"]["vs_own_20d"]
    current_turnover = snapshot["liquidity"]["today_turnover"]
    avg_turnover = snapshot["liquidity"]["avg_turnover_20d"]

    if snapshot["status"] == "UNAVAILABLE":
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
        delivery = {
            "status": snapshot["status"],
            "data_as_of": snapshot["data_as_of"],
            "today_pct": _number(snapshot["today_pct"], 1),
            "avg_5d_pct": _number(snapshot["avg_5d_pct"], 1),
            "avg_15d_pct": _number(snapshot["avg_15d_pct"], 1),
            "avg_20d_pct": _number(snapshot["avg_20d_pct"], 1),
            "vs_own_20d": snapshot["vs_own_20d"],
            "trend": snapshot["baseline_trend"],
            "reason": snapshot["reason"],
        }

    delivery["settlement"] = snapshot.get("settlement")
    if (snapshot.get("settlement") or {}).get("regime") == "T2T":
        delivery["trend"] = "NOT_APPLICABLE"
        delivery["reason"] = snapshot["settlement"]["note"]

    return {
        "delivery": delivery,
        "pre_cycle_delivery": _pre_cycle_delivery_context(cycle, snapshot),
        "volume": {
            "status": "READY" if current_volume is not None and avg_volume is not None else "UNAVAILABLE",
            "today": current_volume,
            "avg_20d": avg_volume,
            "vs_own_20d": volume_ratio,
            "day_change_pct": snapshot["volume"]["day_change_pct"],
        },
        "liquidity": {
            "status": "READY" if current_turnover is not None and avg_turnover is not None else "UNAVAILABLE",
            "today_turnover": current_turnover,
            "avg_turnover_20d": avg_turnover,
            "note": "Turnover is shown as a liquidity reference; no universal liquidity threshold is assumed.",
        },
        "obv": snapshot["obv"],
        "reaction": snapshot["reaction"],
    }


def _cached_index_series(index_name: str) -> pd.Series:
    """Read only already-stored official index closes; GCD never downloads on open.

    This intentionally does not keep a process-level cache.  The daily index
    history refresh writes into this table before the GCD Radar runs, and a
    stale in-memory series would otherwise keep the detail screen showing an
    old ``Unavailable`` state until the web server restarts.
    """
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT date, value FROM india.index_value_history WHERE index_name=:index_name AND source='NIFTY_INDICES_OFFICIAL' ORDER BY date"),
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
    stock_as_of = stock.index[-1].date() if not stock.empty else None
    benchmark_as_of = benchmark.index[-1].date() if not benchmark.empty else None
    if benchmark.empty or benchmark_as_of != stock_as_of:
        return {
            "status": "UNAVAILABLE",
            "index_name": index_name,
            "sessions": 0,
            "stock_return_pct": None,
            "index_return_pct": None,
            "outperformance_pct": None,
            "data_as_of": benchmark_as_of.isoformat() if benchmark_as_of else None,
            "reason": (
                "Official benchmark history has not reached the same completed session as this stock. "
                f"Stock: {stock_as_of.isoformat() if stock_as_of else 'unavailable'}; "
                f"benchmark: {benchmark_as_of.isoformat() if benchmark_as_of else 'unavailable'}."
            ),
        }
    joined = pd.concat({"stock": stock, "benchmark": benchmark}, axis=1, join="inner").dropna().tail(DECISION_LOOKBACK_SESSIONS + 1)
    if len(joined) < 6:
        return {
            "status": "UNAVAILABLE", "index_name": index_name, "sessions": 0,
            "stock_return_pct": None, "index_return_pct": None, "outperformance_pct": None,
            "data_as_of": benchmark_as_of.isoformat() if benchmark_as_of else None,
            "reason": "At least six same-date completed stock and benchmark closes are required for relative strength.",
        }
    stock_return = (joined["stock"].iloc[-1] / joined["stock"].iloc[0] - 1) * 100
    index_return = (joined["benchmark"].iloc[-1] / joined["benchmark"].iloc[0] - 1) * 100
    return {
        "status": "READY",
        "index_name": index_name,
        "sessions": len(joined) - 1,
        "stock_return_pct": _number(stock_return),
        "index_return_pct": _number(index_return),
        "outperformance_pct": _number(stock_return - index_return),
        "data_as_of": benchmark_as_of.isoformat() if benchmark_as_of else None,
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
    data_as_of = pd.Timestamp(history.iloc[-1]["DATE"]).date()
    return {
        "sector": sector,
        "industry": industry,
        "nifty_relative": nifty,
        "sector_relative": sector_relative,
        "market_participation": get_index_participation_snapshot("Nifty 50", as_of=data_as_of),
        "sector_participation": get_index_participation_snapshot(sector_index, as_of=data_as_of)
        if sector_index else get_index_participation_snapshot(""),
        "note": "Relative strength uses only locally cached official index closes; unavailable means that benchmark has not been stored yet.",
    }


def _benchmark_regime(index_name: str | None, direction: str, *, expected_as_of: date | None = None) -> dict:
    """Classify the current benchmark state from already-cached closes only."""
    if not index_name:
        return {
            "status": "UNAVAILABLE", "index_name": None, "close": None, "ma20": None, "ma50": None,
            "history_observations": 0, "required_observations": 50, "data_as_of": None,
            "reason": "No mapped sector benchmark is stored for this stock.",
        }
    series = _cached_index_series(index_name).dropna()
    observations = int(len(series))
    data_as_of = series.index[-1].date() if observations else None
    if expected_as_of and data_as_of != expected_as_of:
        return {
            "status": "UNAVAILABLE", "index_name": index_name, "close": None, "ma20": None, "ma50": None,
            "history_observations": observations, "required_observations": 50,
            "data_as_of": data_as_of.isoformat() if data_as_of else None,
            "reason": (
                "Official benchmark is not yet aligned with the stock's completed session: "
                f"expected {expected_as_of.isoformat()}, found {data_as_of.isoformat() if data_as_of else 'unavailable'}."
            ),
        }
    if len(series) < 50:
        return {
            "status": "UNAVAILABLE", "index_name": index_name, "close": None, "ma20": None, "ma50": None,
            "history_observations": observations, "required_observations": 50,
            "data_as_of": series.index[-1].date().isoformat() if observations else None,
            "reason": f"Benchmark history is building: {observations}/50 locally stored completed closes are available for the regime read.",
        }
    close = float(series.iloc[-1])
    ma20 = float(series.rolling(20).mean().iloc[-1])
    ma50 = float(series.rolling(50).mean().iloc[-1])
    bullish_structure = close > ma50 and ma20 > ma50
    bearish_structure = close < ma50 and ma20 < ma50
    supportive = bullish_structure if direction == "bullish" else bearish_structure
    against = bearish_structure if direction == "bullish" else bullish_structure
    status = "SUPPORTIVE" if supportive else "AGAINST" if against else "NEUTRAL"
    return {
        "status": status,
        "index_name": index_name,
        "close": _number(close),
        "ma20": _number(ma20),
        "ma50": _number(ma50),
        "history_observations": observations,
        "required_observations": 50,
        "data_as_of": series.index[-1].date().isoformat(),
        "reason": "Current benchmark structure is separate from historical cycle evidence.",
    }


def _market_regime(history: pd.DataFrame, direction: str, sector: dict) -> dict:
    """Expose market and sector support without letting them rewrite history."""
    stock_as_of = pd.Timestamp(history.iloc[-1]["DATE"]).date()
    market = _benchmark_regime("Nifty 50", direction, expected_as_of=stock_as_of)
    sector_benchmark = (sector.get("sector_relative") or {}).get("index_name")
    sector_regime = _benchmark_regime(
        str(sector_benchmark) if sector_benchmark else None,
        direction,
        expected_as_of=stock_as_of,
    )
    statuses = [market["status"], sector_regime["status"]]
    if "AGAINST" in statuses:
        overall = "AGAINST"
    elif market["status"] == "SUPPORTIVE" and sector_regime["status"] in {"SUPPORTIVE", "UNAVAILABLE"}:
        overall = "SUPPORTIVE"
    else:
        overall = "NEUTRAL"
    return {
        "overall": overall,
        "market": market,
        "sector": sector_regime,
        "note": "Market and sector regime are current context. They do not change the historical cycle score or win rate.",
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


def _confirmation_scorecard(*, validation: dict, seasonality: dict, technical: dict, market_regime: dict, participation: dict) -> dict:
    """Expose the independent evidence behind a current GCD review.

    This is deliberately a named-check scorecard, rather than another hidden
    trading score.  It never changes the calendar cycle's historical ranking;
    it only makes the current review conditions readable in one place.
    """
    checks: list[dict] = []

    validation_status = str(validation.get("status") or "UNPROVEN")
    checks.append({
        "key": "historical",
        "label": "Held-out cycle evidence",
        "status": "SUPPORTING" if validation_status == "VALIDATED" else "CAUTION" if validation_status == "UNPROVEN" else "CONFLICTING",
        "detail": "Newest completed years confirmed the cycle." if validation_status == "VALIDATED" else validation.get("reason") or "Independent validation is not available yet.",
    })

    seasonal_status = str(seasonality.get("status") or "INSUFFICIENT")
    checks.append({
        "key": "seasonality",
        "label": "Independent seasonality",
        "status": "SUPPORTING" if seasonal_status == "ALIGNED" else "CAUTION" if seasonal_status in {"PARTIAL", "INSUFFICIENT"} else "CONFLICTING",
        "detail": seasonality.get("summary") or "No separate full-month seasonal audit is available.",
    })

    daily = str((technical.get("daily") or {}).get("cycle_alignment") or "UNAVAILABLE")
    weekly = str((technical.get("weekly") or {}).get("cycle_alignment") or "UNAVAILABLE")
    technical_status = "SUPPORTING" if daily == weekly == "ALIGNED" else "CONFLICTING" if "CONFLICTING" in {daily, weekly} else "CAUTION"
    checks.append({
        "key": "technical",
        "label": "Daily / Weekly structure",
        "status": technical_status,
        "detail": f"Daily {daily.lower().replace('_', ' ')} · Weekly {weekly.lower().replace('_', ' ')}.",
    })

    delivery = participation.get("delivery") or {}
    pre_cycle = participation.get("pre_cycle_delivery") or {}
    obv = participation.get("obv") or {}
    reaction = participation.get("reaction") or {}
    has_negative_participation = pre_cycle.get("signal") == "FADING" or obv.get("trend") == "FALLING" or reaction.get("label") == "DISTRIBUTION"
    has_positive_participation = pre_cycle.get("signal") == "BUILDING" or obv.get("trend") == "RISING" or reaction.get("label") == "ACCUMULATION"
    checks.append({
        "key": "participation",
        "label": "Delivery, volume & OBV",
        "status": "CONFLICTING" if has_negative_participation else "SUPPORTING" if has_positive_participation else "CAUTION",
        "detail": f"Delivery {str(delivery.get('trend') or 'unavailable').lower()} · pre-cycle {str(pre_cycle.get('signal') or 'unavailable').lower()} · OBV {str(obv.get('trend') or 'unavailable').lower()} · price/volume {str(reaction.get('label') or 'unavailable').lower()}.",
    })

    regime = str(market_regime.get("overall") or "NEUTRAL")
    checks.append({
        "key": "market_regime",
        "label": "Market & sector regime",
        "status": "SUPPORTING" if regime == "SUPPORTIVE" else "CONFLICTING" if regime == "AGAINST" else "CAUTION",
        "detail": (market_regime.get("note") or "Current benchmark context is separate from the historical cycle score."),
    })

    supporting = sum(check["status"] == "SUPPORTING" for check in checks)
    conflicting = sum(check["status"] == "CONFLICTING" for check in checks)
    waiting = sum(check["status"] == "CAUTION" for check in checks)
    overall = "CONFIRMED" if supporting >= 4 and conflicting == 0 else "BUILDING" if supporting >= 3 and conflicting == 0 else "CAUTION"
    return {
        "status": overall,
        "supporting_checks": supporting,
        "caution_checks": waiting,
        "conflicting_checks": conflicting,
        "checks": checks,
        "note": "This scorecard is a transparent research checklist. It does not alter the historical GCD score, create an order, or give a price level.",
    }


def _research_summary_snapshot(*, plan: dict, technical: dict, market_regime: dict, seasonality: dict, confirmation: dict, outcome_tracking: dict | None = None) -> dict:
    """Return the few current checks that matter at a glance.

    This is deliberately a labelled summary, rather than a second ranking
    system.  The detailed evidence cards remain the source of explanation.
    """
    participation_check = next(
        (check for check in confirmation.get("checks") or [] if check.get("key") == "participation"),
        {},
    )
    current_outcome = (outcome_tracking or {}).get("current") or {}
    return {
        "status": confirmation.get("status") or "CAUTION",
        "supporting_checks": int(confirmation.get("supporting_checks") or 0),
        "total_checks": len(confirmation.get("checks") or []),
        "seasonality": seasonality.get("status") or "INSUFFICIENT",
        "daily_alignment": ((technical.get("daily") or {}).get("cycle_alignment") or "UNAVAILABLE"),
        "weekly_alignment": ((technical.get("weekly") or {}).get("cycle_alignment") or "UNAVAILABLE"),
        "participation": participation_check.get("status") or "CAUTION",
        "market_regime": market_regime.get("overall") or "NEUTRAL",
        "outcome": current_outcome.get("status") or (outcome_tracking or {}).get("status") or "WAITING",
        "posture": plan.get("posture") or "PREPARE",
    }


def _research_summary(*, plan: dict, technical: dict, validation: dict, market_regime: dict, participation: dict, seasonality: dict | None = None, confirmation: dict | None = None, outcome_tracking: dict | None = None) -> str:
    """Return one plain-language research line shared by the GCD detail view.

    This is a compact orientation aid, not another score.  It deliberately
    explains a ``WAIT`` pre-cycle reading as a timing state so an em dash in
    the delivery card cannot be mistaken for missing market data.
    """
    validation_status = validation.get("status")
    validation_text = {
        "VALIDATED": "Held-out validation passed",
        "WEAK": "Held-out validation is weak",
        "UNPROVEN": "Independent held-out history is not yet available",
    }.get(validation_status, "Held-out validation is unavailable")

    market = (market_regime.get("market") or {}).get("status")
    sector = (market_regime.get("sector") or {}).get("status")
    overall = market_regime.get("overall")
    market_data = market_regime.get("market") or {}
    sector_data = market_regime.get("sector") or {}
    building = []
    for benchmark in (market_data, sector_data):
        observed = benchmark.get("history_observations")
        required = benchmark.get("required_observations")
        if benchmark.get("status") == "UNAVAILABLE" and benchmark.get("index_name") and isinstance(observed, int) and isinstance(required, int) and observed < required:
            building.append(f"{benchmark['index_name']} {observed}/{required}")
    if building:
        regime_text = f"benchmark history is building ({', '.join(building)} completed closes)"
    elif market == "UNAVAILABLE" and sector == "UNAVAILABLE":
        regime_text = "market and sector benchmarks are unavailable"
    elif market == "UNAVAILABLE" or sector == "UNAVAILABLE":
        regime_text = "market or sector context is incomplete"
    elif overall == "SUPPORTIVE":
        regime_text = "market and sector regime is supportive"
    elif overall == "AGAINST":
        regime_text = "market or sector regime is against the cycle"
    else:
        regime_text = "market and sector regime is neutral"

    daily = (technical.get("daily") or {}).get("cycle_alignment", "UNAVAILABLE").lower()
    weekly = (technical.get("weekly") or {}).get("cycle_alignment", "UNAVAILABLE").lower()
    technical_text = f"Daily is {daily} and Weekly is {weekly}"

    delivery = participation.get("delivery") or {}
    delivery_text = f"delivery is {str(delivery.get('trend') or 'unavailable').lower()}"
    pre_cycle = participation.get("pre_cycle_delivery") or {}
    pre_cycle_signal = pre_cycle.get("signal")
    if pre_cycle_signal == "WAIT":
        pre_cycle_text = "pre-cycle delivery is waiting because the window is more than 20 calendar days away"
    elif pre_cycle_signal == "BUILDING":
        pre_cycle_text = "pre-cycle delivery is building"
    elif pre_cycle_signal == "FADING":
        pre_cycle_text = "pre-cycle delivery is fading"
    elif pre_cycle_signal == "NEUTRAL":
        pre_cycle_text = "pre-cycle delivery is neutral"
    else:
        pre_cycle_text = "pre-cycle delivery is unavailable"

    posture = plan.get("posture")
    action_text = "continue a current review" if posture == "ACTIVE_REVIEW" else "prepare a watchlist only"
    scorecard_text = ""
    if confirmation:
        total_checks = len(confirmation.get("checks") or [])
        scorecard_text = f" {confirmation.get('supporting_checks', 0)}/{total_checks or 5} current checks are supporting."
    seasonality_text = f" Seasonality is {str((seasonality or {}).get('status') or 'insufficient').lower()}." if seasonality is not None else ""
    outcome = ((outcome_tracking or {}).get("current") or {}).get("status") or (outcome_tracking or {}).get("status")
    outcome_text = f" Live outcome audit is {str(outcome).lower()}." if outcome else ""
    return f"{validation_text}; {regime_text}; {technical_text}; {delivery_text}, while {pre_cycle_text} — {action_text}.{scorecard_text}{seasonality_text}{outcome_text}"


def _decision_context(symbol: str, history: pd.DataFrame, cycle: dict, *, outcome_tracking: dict | None = None) -> dict:
    technical = _technical_context(history, cycle["direction"])
    sector = _sector_context(symbol, history)
    plan = _decision_plan(cycle, technical)
    validation = cycle.get("validation") or _out_of_sample_validation(cycle.get("annual_results") or [])
    risk_profile = cycle.get("risk_profile") or _risk_profile(cycle.get("annual_results") or [])
    market_regime = _market_regime(history, cycle["direction"], sector)
    participation = _participation_context(history, cycle)
    seasonality = _seasonality_confirmation(history, cycle)
    confirmation = _confirmation_scorecard(
        validation=validation,
        seasonality=seasonality,
        technical=technical,
        market_regime=market_regime,
        participation=participation,
    )
    return {
        "summary": _research_summary(
            plan=plan,
            technical=technical,
            validation=validation,
            market_regime=market_regime,
            participation=participation,
            seasonality=seasonality,
            confirmation=confirmation,
            outcome_tracking=outcome_tracking,
        ),
        "research_summary": _research_summary_snapshot(
            plan=plan,
            technical=technical,
            market_regime=market_regime,
            seasonality=seasonality,
            confirmation=confirmation,
            outcome_tracking=outcome_tracking,
        ),
        "plan": plan,
        "technical": technical,
        "sector": sector,
        "validation": validation,
        "risk_profile": risk_profile,
        "market_regime": market_regime,
        "participation": participation,
        "confirmation": confirmation,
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


def _outcome_tracking(symbol: str, cycle_id: str, anchor_date: str) -> dict:
    """Read persisted live-cycle follow-through without touching price data.

    The tracker table may be absent only while a desktop instance is starting
    before its migration has run.  In that narrow case the report stays fully
    usable and honestly labels the audit as waiting instead of failing the
    entire GCD explorer.
    """
    try:
        anchor_year = date.fromisoformat(anchor_date).year
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT window_year, calendar_anchor, direction, window_sessions, status,
                           source_as_of, entry_date, exit_date, entry_close, exit_close,
                           raw_return_pct, directed_return_pct, maximum_adverse_pct, outcome
                    FROM india.gcd_cycle_outcomes
                    WHERE symbol=:symbol AND cycle_id=:cycle_id
                    ORDER BY window_year DESC
                    LIMIT 6
                    """
                ),
                {"symbol": symbol, "cycle_id": cycle_id},
            ).mappings().all()
    except Exception:
        return {"status": "WAITING", "current": None, "recent": [], "note": "Outcome audit will appear after the next completed after-market refresh."}

    def public(row: dict) -> dict:
        return {
            "window_year": int(row["window_year"]),
            "calendar_anchor": row["calendar_anchor"].isoformat(),
            "direction": row["direction"],
            "window_sessions": int(row["window_sessions"]),
            "status": row["status"],
            "source_as_of": row["source_as_of"].isoformat(),
            "entry_date": row["entry_date"].isoformat() if row["entry_date"] else None,
            "exit_date": row["exit_date"].isoformat() if row["exit_date"] else None,
            "entry_close": _number(row["entry_close"]),
            "exit_close": _number(row["exit_close"]),
            "raw_return_pct": _number(row["raw_return_pct"]),
            "directed_return_pct": _number(row["directed_return_pct"]),
            "maximum_adverse_pct": _number(row["maximum_adverse_pct"]),
            "outcome": row["outcome"],
        }

    recent = [public(row) for row in rows]
    current = next((row for row in recent if row["window_year"] == anchor_year), None)
    return {
        "status": "READY" if current else "WAITING",
        "current": current,
        "recent": recent,
        "note": "Live follow-through is saved only for windows that entered the GCD review queue. It uses the same canonical daily prices and never changes historical cycle evidence.",
    }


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
                # These independent layers are attached for transparent
                # display, but neither changes the score above.
                "validation": _out_of_sample_validation(annual),
                "risk_profile": _risk_profile(annual),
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
    # Membership and cached benchmark reads are symbol-level facts; load them
    # once rather than repeating database work for every calendar month.
    sector = _sector_context(symbol, history)
    market_regime_by_direction = {
        direction: _market_regime(history, direction, sector)
        for direction in technical_by_direction
    }
    # Delivery/OBV describe this stock's same history, not its calendar month.
    # Reuse the exact snapshot across windows; only pre-cycle timing varies.
    participation_snapshot = build_delivery_snapshot(history)
    for cycle in selected.values():
        seasonality = _seasonality_confirmation(history, cycle)
        technical = technical_by_direction[cycle["direction"]]
        market_regime = market_regime_by_direction[cycle["direction"]]
        daily_alignment = technical["daily"]["cycle_alignment"]
        weekly_alignment = technical["weekly"]["cycle_alignment"]
        technical_aligned = sum(value == "ALIGNED" for value in (daily_alignment, weekly_alignment))
        technical_conflicting = any(value == "CONFLICTING" for value in (daily_alignment, weekly_alignment))
        validation_status = (cycle.get("validation") or {}).get("status")
        if validation_status == "VALIDATED" and seasonality["status"] == "ALIGNED" and technical_aligned == 2 and market_regime["overall"] != "AGAINST":
            stage = "READY_FOR_REVIEW"
        elif market_regime["overall"] != "AGAINST" and (seasonality["status"] == "ALIGNED" or technical_aligned > 0):
            stage = "WATCH_CLOSELY"
        else:
            stage = "CYCLE_ONLY"

        # Ranking is intentionally presented as a queue priority, not a new
        # trading score. It makes the why-visible order readable: historical
        # evidence first, then independent current-context confirmations.
        priority = cycle["score"]
        priority += 12 if seasonality["status"] == "ALIGNED" else 4 if seasonality["status"] == "PARTIAL" else 0
        priority += technical_aligned * 6
        priority += 8 if validation_status == "VALIDATED" else -5 if validation_status == "WEAK" else -8
        priority += 5 if market_regime["overall"] == "SUPPORTIVE" else -10 if market_regime["overall"] == "AGAINST" else 0
        risk_status = (cycle.get("risk_profile") or {}).get("status")
        priority += 3 if risk_status == "CONTAINED" else -3 if risk_status == "HIGH_VARIATION" else 0
        priority -= 8 if technical_conflicting else 0
        # The Radar is calculated once after market and is the source used by
        # the mobile bot. Persist the evidence behind the score as well, so a
        # Telegram detail request can be immediate and never needs to rerun a
        # symbol's historical calculation during a conversation.
        public_cycle = _json_safe(cycle)
        participation = _participation_context(history, cycle, snapshot=participation_snapshot)
        confirmation = _confirmation_scorecard(
            validation=cycle["validation"],
            seasonality=seasonality,
            technical=technical,
            market_regime=market_regime,
            participation=participation,
        )
        rows.append({
            "symbol": symbol,
            "sector": sector.get("sector"),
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
            "validation": cycle["validation"],
            "risk_profile": cycle["risk_profile"],
            "market_regime": market_regime,
            "confirmation": confirmation,
            "participation": {
                "delivery": participation["delivery"],
                "pre_cycle_delivery": participation["pre_cycle_delivery"],
                "volume": participation["volume"],
                "obv": participation["obv"],
                "reaction": participation["reaction"],
                "liquidity": participation["liquidity"],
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
    outcome_tracking = _outcome_tracking(symbol, selected["cycle_id"], selected["anchor_date"])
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
        "outcome_tracking": outcome_tracking,
        # Evidence is intentionally returned as separate named sections.  It
        # must not alter ranking or be mistaken for a hidden trading score.
        "decision_context": _decision_context(symbol, history, selected, outcome_tracking=outcome_tracking),
    }
