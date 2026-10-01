"""Higher-timeframe trend / lower-timeframe RSI-40 pullback analysis.

This is intentionally separate from the GFS 60->40->60 reversal reader.
Here an active 60-band trend on the parent timeframe makes a 40-band reclaim
on its child timeframe a *pullback context*, not a reversal call.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from app.engines.indicators.ema import ema
from app.engines.indicators.rsi import rsi


@dataclass(frozen=True)
class TrendSupportRead:
    timeframe: str
    state: str
    rsi: float | None
    ema20: float | None
    ema50: float | None
    reason: str
    as_of: str | None

    def payload(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class PullbackRead:
    timeframe: str
    state: str
    rsi: float | None
    rsi_low: float | None
    entry_above: float | None
    invalid_below: float | None
    reason: str
    as_of: str | None

    def payload(self) -> dict:
        return asdict(self)


def _value(number: object) -> float | None:
    return round(float(number), 2) if number is not None and pd.notna(number) else None


def _date(value: object) -> str | None:
    return str(pd.Timestamp(value).date()) if value is not None and pd.notna(value) else None


def _valid(frame: pd.DataFrame | None) -> pd.DataFrame | None:
    required = {"open", "high", "low", "close"}
    if frame is None or len(frame) < 55 or not required.issubset(frame.columns):
        return None
    result = frame.dropna(subset=["open", "high", "low", "close"]).copy().reset_index(drop=True)
    return result if len(result) >= 55 else None


def _as_of(frame: pd.DataFrame) -> str | None:
    return _date(frame["DATE"].iloc[-1]) if "DATE" in frame.columns else None


def read_trend_support(frame: pd.DataFrame | None, timeframe: str) -> TrendSupportRead:
    """Read the user's parent-timeframe condition.

    Active means the latest RSI is at/above 50 and the *latest* 60-band leg
    has not subsequently broken below 50.  This avoids treating an old
    historic 60 reading as current strength, without adding a fixed-duration
    requirement.
    """
    data = _valid(frame)
    if data is None:
        return TrendSupportRead(timeframe, "DATA_UNAVAILABLE", None, None, None, "At least 55 stored candles are required.", None)

    close = data["close"].astype(float)
    values = rsi(close, 14)
    ema20 = ema(close, 20)
    ema50 = ema(close, 50)
    current = float(values.iloc[-1])
    current_ema20 = float(ema20.iloc[-1])
    current_ema50 = float(ema50.iloc[-1])
    momentum_positions = [int(index) for index in values.index[(values >= 60).fillna(False)]]
    if not momentum_positions:
        return TrendSupportRead(timeframe, "NO_60_SUPPORT", _value(current), _value(current_ema20), _value(current_ema50), "No active RSI 60-band leg is available in stored candles.", _as_of(data))

    last_60 = momentum_positions[-1]
    after_60 = values.iloc[last_60:].dropna()
    holds_50 = not after_60.empty and float(after_60.min()) >= 50
    ma_support = float(close.iloc[-1]) >= current_ema50 and current_ema20 >= current_ema50
    if current >= 50 and holds_50 and ma_support:
        reason = "RSI is holding above 50 after its latest 60-band leg; price is above EMA50 and EMA20 is above EMA50."
        state = "ACTIVE_60_SUPPORT"
    elif current >= 50 and holds_50:
        reason = "RSI is holding above 50 after its latest 60-band leg; EMA alignment is not fully supportive yet."
        state = "ACTIVE_RSI_ONLY"
    else:
        reason = "The latest RSI 60-band leg has lost the 50 floor, so this timeframe is not an active parent trend."
        state = "TREND_PAUSED"
    return TrendSupportRead(timeframe, state, _value(current), _value(current_ema20), _value(current_ema50), reason, _as_of(data))


def read_40_pullback(frame: pd.DataFrame | None, timeframe: str) -> PullbackRead:
    """Read a current lower-timeframe 40-band pullback.

    A 35-38 RSI sweep stays valid only after it reclaims 40.  Below 35 is
    marked as a lost band rather than a buy.  Entry is above the first green
    reclaim candle's high; invalidation is the pullback swing low.
    """
    data = _valid(frame)
    if data is None:
        return PullbackRead(timeframe, "DATA_UNAVAILABLE", None, None, None, None, "At least 55 stored candles are required.", None)

    close = data["close"].astype(float)
    values = rsi(close, 14)
    current = float(values.iloc[-1])
    momentum_positions = [int(index) for index in values.index[(values >= 60).fillna(False)]]
    pullback_positions = [int(index) for index in values.index[(values <= 45).fillna(False)]]
    start = next(
        (position for position in reversed(momentum_positions) if any(pullback > position for pullback in pullback_positions)),
        None,
    )
    if start is None:
        state = "APPROACHING_40" if 40 <= current <= 45 else "NOT_IN_BUY_ZONE"
        return PullbackRead(timeframe, state, _value(current), None, None, None, "RSI has not made a current 60-band-to-40-band pullback yet.", _as_of(data))

    sequence_rsi = values.iloc[start:].dropna()
    low_index = int(sequence_rsi.idxmin())
    low_rsi = float(values.iloc[low_index])
    low_price = float(data["low"].iloc[low_index])
    green_reclaims = [
        int(index)
        for index in data.iloc[low_index:].index
        if float(data["close"].iloc[index]) >= float(data["open"].iloc[index]) and float(values.iloc[index]) >= 40
    ]
    reclaim_index = green_reclaims[0] if green_reclaims else None
    entry_above = float(data["high"].iloc[reclaim_index]) if reclaim_index is not None else None

    if current < 35:
        state = "BAND_LOST"
        reason = "RSI is below 35. Wait for a fresh reclaim; this is not a 40-band buy state."
    elif current < 40:
        state = "SWEEP_WAIT"
        reason = "RSI is sweeping below 40. A 35-38 sweep can be valid only after a green reclaim above 40."
    elif reclaim_index is None:
        state = "APPROACHING_40"
        reason = "RSI is near/above 40, but a green 40-band reclaim candle is not confirmed yet."
    elif current <= 55 and float(close.iloc[-1]) > entry_above:
        state = "RECLAIM_READY"
        reason = "RSI reclaimed 40 after the pullback and price cleared the green reclaim candle's high."
    elif current <= 55:
        state = "HOLD_40"
        reason = "RSI reclaimed 40; wait for price to clear the green reclaim candle's high."
    else:
        state = "PULLBACK_COMPLETED"
        reason = "The 40-band pullback has already expanded away from the buying area."
    return PullbackRead(timeframe, state, _value(current), _value(low_rsi), _value(entry_above), _value(low_price), reason, _as_of(data))


def parent_active(*reads: TrendSupportRead) -> bool:
    return all(read.state in {"ACTIVE_60_SUPPORT", "ACTIVE_RSI_ONLY"} for read in reads)
