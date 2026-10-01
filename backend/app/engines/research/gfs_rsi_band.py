"""GFS-style RSI band sequence analysis.

This module deliberately describes *context*, not a trading recommendation.
It uses the one shared Wilder RSI implementation and EMA20/EMA50 trend
context. It has no fixed "must take N days" rule: it describes the latest
soft RSI-band lifecycle (bullish 60-to-40 pullback or bearish 40-to-60 rally)
in the available candles.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

import pandas as pd

from app.engines.indicators.ema import ema
from app.engines.indicators.rsi import rsi


Timeframe = Literal["1m", "1w", "1d", "1h", "15m"]

RSI_SUPPORT = 40.0
RSI_MOMENTUM = 60.0
RSI_SWEEP_LOW = 35.0
RSI_SWEEP_HIGH = 38.0


@dataclass(frozen=True)
class BandRead:
    timeframe: str
    side: str
    stage: str
    pattern: str
    rsi: float | None
    rsi_low: float | None
    price: float | None
    ema20: float | None
    ema50: float | None
    ma_context: str
    trigger_level: float | None
    invalidation_level: float | None
    support_respected: bool
    green_response: bool
    bullish_divergence: bool
    reason: str
    as_of: str | None

    def payload(self) -> dict:
        return asdict(self)


def _number(value: object) -> float | None:
    return round(float(value), 2) if value is not None and pd.notna(value) else None


def _as_of(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    return str(pd.Timestamp(value).date())


def _empty(timeframe: str, reason: str) -> BandRead:
    return BandRead(
        timeframe=timeframe,
        side="NEUTRAL",
        stage="INSUFFICIENT_DATA",
        pattern="NONE",
        rsi=None,
        rsi_low=None,
        price=None,
        ema20=None,
        ema50=None,
        ma_context="INSUFFICIENT_DATA",
        trigger_level=None,
        invalidation_level=None,
        support_respected=False,
        green_response=False,
        bullish_divergence=False,
        reason=reason,
        as_of=None,
    )


def _ma_context(close: float, ema20_value: float, ema50_value: float) -> str:
    if ema20_value >= ema50_value and close >= ema20_value:
        return "STRONG_TREND"
    if ema20_value >= ema50_value and close >= ema50_value:
        return "HEALTHY_PULLBACK"
    if ema20_value >= ema50_value:
        return "DEEP_RESET"
    if close >= ema20_value:
        return "EARLY_RECOVERY"
    return "WEAK_STRUCTURE"


def _is_consolidating(frame: pd.DataFrame) -> bool:
    """Soft evidence only; never a required candle-count rule."""
    recent = frame.tail(min(6, len(frame)))
    if recent.empty:
        return False
    price = float(recent["close"].iloc[-1])
    span = float(recent["high"].max()) - float(recent["low"].min())
    return price > 0 and span / price <= 0.04


def _recent_bullish_divergence(frame: pd.DataFrame, rsi_values: pd.Series, low_index: int) -> bool:
    """Conservative optional evidence: a later/equal price low with higher RSI.

    It is never used as a hard gate; displaying it only makes the evidence
    legible when it exists.
    """
    if low_index < 4:
        return False
    prior = frame.iloc[:low_index]
    prior_rsi = rsi_values.iloc[:low_index]
    if prior.empty or prior_rsi.dropna().empty:
        return False
    prior_low_pos = int(prior["low"].astype(float).values.argmin())
    prior_low = float(prior["low"].iloc[prior_low_pos])
    prior_rsi_value = prior_rsi.iloc[prior_low_pos]
    current_rsi_value = rsi_values.iloc[low_index]
    if pd.isna(prior_rsi_value) or pd.isna(current_rsi_value):
        return False
    return float(frame["low"].iloc[low_index]) <= prior_low and float(current_rsi_value) > float(prior_rsi_value)


def analyze_rsi_band(frame: pd.DataFrame, timeframe: Timeframe) -> BandRead:
    """Read the latest completed RSI 60 -> 40-band sequence in ``frame``.

    The historical window only bounds computation.  It does not impose a
    duration condition on the setup: one valid reclaim can be enough.
    """
    required = {"open", "high", "low", "close"}
    if frame is None or len(frame) < 55 or not required.issubset(frame.columns):
        return _empty(timeframe, "At least 55 completed OHLC candles are required.")

    data = frame.copy().dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    if len(data) < 55:
        return _empty(timeframe, "Not enough completed OHLC candles after cleanup.")

    close = data["close"].astype(float)
    rsi_values = rsi(close, 14)
    ema20_values = ema(close, 20)
    ema50_values = ema(close, 50)
    if pd.isna(rsi_values.iloc[-1]) or pd.isna(ema50_values.iloc[-1]):
        return _empty(timeframe, "Indicator warm-up is incomplete.")

    latest_rsi = float(rsi_values.iloc[-1])
    latest_close = float(close.iloc[-1])
    latest_ema20 = float(ema20_values.iloc[-1])
    latest_ema50 = float(ema50_values.iloc[-1])
    ma_context = _ma_context(latest_close, latest_ema20, latest_ema50)

    # These are bands, not exact triggers. The latest relevant leg is used
    # to avoid calling an old historical touch a current setup.
    momentum_positions = [int(i) for i in rsi_values.index[(rsi_values >= RSI_MOMENTUM).fillna(False)]]
    support_positions = [int(i) for i in rsi_values.index[(rsi_values <= 45).fillna(False)]]
    start = next(
        (position for position in reversed(momentum_positions) if any(support > position for support in support_positions)),
        momentum_positions[-1] if momentum_positions else None,
    )
    sequence = data.iloc[start:] if start is not None else data
    sequence_rsi = rsi_values.iloc[start:] if start is not None else rsi_values
    valid_rsi = sequence_rsi.dropna()
    if valid_rsi.empty:
        return _empty(timeframe, "No valid RSI values in the latest context.")

    local_low_label = valid_rsi.idxmin()
    low_index = int(local_low_label)
    local_rsi_low = float(rsi_values.iloc[low_index])
    local_low_price = float(data["low"].iloc[low_index])
    after_low = data.iloc[low_index:]
    after_low_rsi = rsi_values.iloc[low_index:]
    reclaimed = latest_rsi >= RSI_SUPPORT
    green_response = bool(((after_low["close"].astype(float) >= after_low["open"].astype(float)) & (after_low_rsi >= RSI_SUPPORT)).any())
    support_respected = reclaimed and local_rsi_low <= RSI_SUPPORT and green_response
    has_momentum_leg = start is not None and start < low_index
    sweep = local_rsi_low < RSI_SUPPORT
    deep_sweep = RSI_SWEEP_LOW <= local_rsi_low <= RSI_SWEEP_HIGH or local_rsi_low < RSI_SWEEP_LOW
    pattern = (
        "DEEP_SWEEP" if local_rsi_low < RSI_SWEEP_LOW else
        "SWEEP_RECLAIM" if deep_sweep else
        "FORTY_UNDERCUT" if sweep else
        "FORTY_BASE" if RSI_SUPPORT <= local_rsi_low <= 45 else
        "NONE"
    )

    # A trigger is the high of the base after the RSI low, excluding the
    # current bar.  It avoids labeling the current candle's own high as an
    # already-confirmed breakout.
    base_before_current = data.iloc[low_index:-1]
    trigger_level = float(base_before_current["high"].max()) if len(base_before_current) else None
    invalidation_level = local_low_price if has_momentum_leg else None
    price_breakout = trigger_level is not None and latest_close > trigger_level
    divergence = _recent_bullish_divergence(data, rsi_values, low_index)

    rsi_change = float(rsi_values.iloc[-1] - rsi_values.iloc[-2]) if len(rsi_values) > 1 else 0.0
    base_evidence = _is_consolidating(after_low)
    # A bear-side rally can temporarily move above EMA20 while the broader
    # EMA20<EMA50 structure remains weak. Do not misclassify that as bullish
    # merely because of the short rebound.
    bearish_context = latest_ema20 < latest_ema50 and latest_close < latest_ema50
    bullish_context = not bearish_context

    # Bearish mirror: inside a weak structure, RSI rallies from the lower
    # band toward 60, then bases/rejects there. Exact 60 touch and a fixed
    # number of candles are never required.
    lower_positions = [int(i) for i in rsi_values.index[(rsi_values <= 45).fillna(False)]]
    upper_positions = [int(i) for i in rsi_values.index[(rsi_values >= 55).fillna(False)]]
    bear_start = next(
        (position for position in reversed(lower_positions) if any(upper > position for upper in upper_positions)),
        None,
    )
    bear_trigger: float | None = None
    bear_invalidation: float | None = None
    if bear_start is not None:
        bear_sequence = rsi_values.iloc[bear_start:].dropna()
        bear_high_index = int(bear_sequence.idxmax())
        bear_invalidation = float(data["high"].iloc[bear_high_index])
        after_high_before_current = data.iloc[bear_high_index:-1]
        bear_trigger = float(after_high_before_current["low"].min()) if len(after_high_before_current) else None

    if not bullish_context:
        side = "BEARISH"
        trigger_level = bear_trigger
        invalidation_level = bear_invalidation
        support_respected = False
        green_response = False
        pattern = "SIXTY_ZONE_RALLY"
        if latest_rsi >= 52 and latest_rsi <= 63:
            stage = "SIXTY_ZONE_BASE"
            reason = "RSI is in the 60-zone after a lower-band rally; watch for sideways behaviour or rejection, not an exact 60 touch."
        elif bear_start is not None and latest_rsi >= 45 and latest_rsi < 55 and rsi_change < 0:
            stage = "DIRECT_REJECTION"
            reason = "RSI has turned down from the 60-zone; a direct rejection is forming without requiring a long base."
        elif latest_rsi >= 45 and latest_rsi < 55:
            stage = "RALLY_FORMING"
            reason = "RSI is rallying toward the 60-zone inside a weak structure; wait for a base or rejection."
        elif bear_start is not None and latest_rsi < 45:
            stage = "RALLY_COMPLETED"
            reason = "The 60-zone rejection has already moved away from the entry area."
        else:
            stage = "NO_SEQUENCE"
            reason = "No current bearish 60-zone rally/rejection lifecycle is visible."
    else:
        side = "BULLISH"
        if has_momentum_leg and local_rsi_low <= 45 and latest_rsi > 55:
            stage = "PULLBACK_COMPLETED"
            reason = "The 40-zone pullback has already expanded away from the buying area."
        elif has_momentum_leg and local_rsi_low <= 45 and latest_rsi >= 45 and latest_rsi <= 55 and rsi_change > 0:
            stage = "DIRECT_BOUNCE"
            reason = "RSI has turned up from the 40-zone after the pullback; a direct bounce is valid without requiring a long base."
        elif latest_rsi >= 37 and latest_rsi <= 48:
            stage = "FORTY_ZONE_BASE"
            reason = "RSI is near the 40 support band" + (" with price consolidation evidence." if base_evidence else "; watch for hold/reclaim or a direct bounce.")
        elif momentum_positions and latest_rsi > 45 and latest_rsi <= 55:
            stage = "PULLBACK_FORMING"
            reason = "RSI is pulling down from the upper band toward the 40-zone; it is a watch state, not a required exact touch."
        else:
            stage = "NO_SEQUENCE"
            reason = "No current bullish 40-zone pullback lifecycle is visible."

    return BandRead(
        timeframe=timeframe,
        side=side,
        stage=stage,
        pattern=pattern,
        rsi=_number(latest_rsi),
        rsi_low=_number(local_rsi_low),
        price=_number(latest_close),
        ema20=_number(latest_ema20),
        ema50=_number(latest_ema50),
        ma_context=ma_context,
        trigger_level=_number(trigger_level),
        invalidation_level=_number(invalidation_level),
        support_respected=support_respected,
        green_response=green_response,
        bullish_divergence=divergence,
        reason=reason,
        as_of=_as_of(data["DATE"].iloc[-1]) if "DATE" in data.columns else None,
    )


def positional_read(monthly: BandRead, weekly: BandRead, daily: BandRead) -> dict:
    """Combine the user-approved Monthly -> Weekly -> Daily ladder.

    Monthly is structural context, Weekly is the 40-band recovery context,
    and Daily supplies the precise readiness.  No composite score or hidden
    weighting is used.
    """
    reads = (monthly, weekly, daily)
    if any(read.stage == "INSUFFICIENT_DATA" for read in reads):
        return {
            "status": "DATA_PENDING",
            "reason": "Monthly, Weekly and Daily completed-candle data are all required.",
        }

    bullish_monthly = monthly.side == "BULLISH" and monthly.rsi is not None and monthly.rsi >= 50
    bullish_weekly = weekly.side == "BULLISH" and weekly.stage in {"PULLBACK_FORMING", "FORTY_ZONE_BASE", "DIRECT_BOUNCE"}
    bearish_monthly = monthly.side == "BEARISH" and monthly.rsi is not None and monthly.rsi <= 50
    bearish_weekly = weekly.side == "BEARISH" and weekly.stage in {"RALLY_FORMING", "SIXTY_ZONE_BASE", "DIRECT_REJECTION"}

    if bullish_monthly and bullish_weekly and daily.side == "BULLISH" and daily.stage == "DIRECT_BOUNCE":
        return {"status": "READY_BULLISH", "reason": "Monthly trend is constructive, Weekly is in the 40-zone lifecycle, and Daily has a direct 40-zone bounce."}
    if bullish_monthly and bullish_weekly and daily.side == "BULLISH" and daily.stage in {"PULLBACK_FORMING", "FORTY_ZONE_BASE"}:
        return {"status": "WATCHING_BULLISH", "reason": "Monthly trend is constructive and the Weekly/Daily 40-zone pullback lifecycle is developing."}
    if bearish_monthly and bearish_weekly and daily.side == "BEARISH" and daily.stage == "DIRECT_REJECTION":
        return {"status": "READY_BEARISH", "reason": "Monthly structure is weak, Weekly is in the 60-zone rally lifecycle, and Daily is rejecting that zone."}
    if bearish_monthly and bearish_weekly and daily.side == "BEARISH" and daily.stage in {"RALLY_FORMING", "SIXTY_ZONE_BASE"}:
        return {"status": "WATCHING_BEARISH", "reason": "Monthly structure is weak and the Weekly/Daily 60-zone rally/rejection lifecycle is developing."}
    return {
        "status": "NO_SETUP",
        "reason": "The approved Monthly -> Weekly -> Daily alignment is not complete in the latest confirmed candles.",
    }
