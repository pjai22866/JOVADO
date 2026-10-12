"""Deterministic implementations of the user-supplied scanner formulas.

The Chartink links remain *sources of raw scan snapshots*.  This module is
deliberately independent of Chartink: it evaluates the same documented rules
against JOVADO's own canonical candles.  It therefore never alters a source
scan's membership and can be used later to enrich imported scan snapshots.

There are three honest result states:

``MATCH``        all conditions can be evaluated and pass.
``NO_MATCH``     all conditions can be evaluated and at least one fails.
``DATA_REQUIRED`` a required raw input is unavailable.  This is intentionally
                 not converted into a failed/matched result.

Several formulas need provider data that is not currently persisted in JOVADO:
buyer/seller-initiated trade counts (rule 09) and the identity/meaning of the
Chartink ``{33489}`` external reference (rule 11).  The formulas are retained
verbatim as named requirements so no guessed signal can ever be emitted.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Mapping

import numpy as np
import pandas as pd

from app.engines.indicators.rsi import rsi
from app.engines.indicators.bollinger import bollinger_bands

ScannerStatus = Literal["MATCH", "NO_MATCH", "DATA_REQUIRED"]


@dataclass(frozen=True)
class ScannerResult:
    """One symbol's evaluation for one supplied scanner rule."""

    scanner_id: str
    label: str
    status: ScannerStatus
    timeframe: str
    reason: str
    evidence: dict[str, float | int | str | bool | None]
    duplicate_of: str | None = None


@dataclass(frozen=True)
class ScannerDefinition:
    scanner_id: str
    label: str
    timeframe: str
    purpose: str
    requires: tuple[str, ...] = ()
    duplicate_of: str | None = None
    # Calendar history loaded when this formula is evaluated.  This prevents
    # a short shared lookback from silently turning valid monthly/quarterly
    # rules into DATA_REQUIRED, while keeping normal daily scans lightweight.
    history_days: int = 365


SCANNER_DEFINITIONS: tuple[ScannerDefinition, ...] = (
    ScannerDefinition("custom_01_daily_momentum_burst", "Daily Momentum Burst", "1D", "Fresh 5% move after two calm sessions"),
    ScannerDefinition("custom_02_hourly_ema_coil", "Hourly EMA Coil", "1H", "EMA 20/50/100 compression", ("60m_candles",)),
    ScannerDefinition("custom_04_weekly_trend_template", "Weekly Trend Template", "1W", "Weekly trend-template / contraction context", history_days=420),
    ScannerDefinition("custom_05_21d_volume_breakout", "21-Day Volume Breakout", "1D", "Fresh 21-day close breakout with volume"),
    ScannerDefinition("custom_06_21d_volume_breakout_alias", "21-Day Volume Breakout (duplicate source rule)", "1D", "Same formula as rule 05; retained for source provenance", duplicate_of="custom_05_21d_volume_breakout"),
    ScannerDefinition("custom_07_session_momentum", "Session Momentum", "15m + 5m", "Late-session move measured from the opening candle", ("market_cap_cr", "15m_session", "5m_session")),
    ScannerDefinition("custom_08_inside_bar_liquid", "Liquid Inside Bar", "1D", "Inside day with minimum price and volume"),
    ScannerDefinition("custom_09_ema20_microstructure", "20 EMA (Chartink)", "1D", "Exact EMA20 rule with buyer/seller initiated-trade participation", ("market_cap_cr", "buyer_initiated_trades", "seller_initiated_trades")),
    ScannerDefinition("custom_10_three_week_tight", "Three-Week Tight", "1W", "Tight three-week close range with liquidity filters", ("market_cap_cr",)),
    ScannerDefinition("custom_11_250d_trend_template", "250-Day Trend Template", "1D", "EMA stack near 250-day high", ("market_cap_cr", "chartink_reference_33489")),
    ScannerDefinition("custom_12_vcp_tight", "VCP Tight", "1D", "Four-session RVB-band squeeze with EMA 9/21/51 contained inside the band", ("market_cap_cr",)),
    ScannerDefinition("custom_13_vcp_sunil_gurjar", "VCP Scanner by Sunil Gurjar", "1D + 1W", "52-week range and daily SMA 50/200 trend template", ("market_cap_cr",), history_days=420),
    ScannerDefinition("custom_14_ema10_sma21_crossover", "10 EMA / 21 SMA Crossover", "1D", "EMA 10 crosses above SMA 21 on the completed daily candle"),
    ScannerDefinition("custom_15_revised_abct_system", "Revised ABCT System 1", "1D + 1W + 1M", "Weekly and prior-month RSI(14) above 60 with daily volume at least 100,000", history_days=760),
    ScannerDefinition("custom_16_hourly_squeeze_breakout", "Hourly Squeeze Breakout", "1H", "Bollinger Band(20,2) width is at most two ATR(14) with market cap at least ₹5,000 Cr", ("60m_candles", "market_cap_cr")),
    ScannerDefinition("custom_17_daily_squeeze_breakout", "Daily Squeeze Breakout", "1D + 1H + 15m + 5m + 1W", "Multi-timeframe RSI or opening-gap trigger, including the supplied all-timeframe bearish branch", ("60m_candles", "15m_candles", "5m_candles")),
    ScannerDefinition("custom_18_sr_trading_school_a", "SR Trading School A", "1D + 1W", "Daily volume above the supplied SMA(close,20) term, with daily/weekly Bollinger and RSI strength"),
    ScannerDefinition("custom_19_sr_trading_school_b", "SR Trading School B", "1D + 1W + 1M", "RSI(9) strengthening above its 21-period WMA across daily, weekly, and monthly candles", history_days=1_100),
    ScannerDefinition("custom_20_conversion", "Conversion", "1W + 1Q", "Weekly EMA 20/50/100/150/200 compression, breakout above the stack, and two-quarter price floor", history_days=1_750),
    ScannerDefinition("custom_21_npc_scan", "NPC Scan", "1D", "Liquid down day with ATR and volume expansion, closing in the lower 60% of its range"),
    ScannerDefinition("custom_22_chatgpt_hourly_bo", "ChatGPT Hourly BO", "1H", "Hourly SMA 20/50 strength with RSI(14) between 50 and 65 and the supplied high condition", ("60m_candles",)),
)


def _result(definition: ScannerDefinition, status: ScannerStatus, reason: str, **evidence: float | int | str | bool | None) -> ScannerResult:
    return ScannerResult(
        scanner_id=definition.scanner_id,
        label=definition.label,
        status=status,
        timeframe=definition.timeframe,
        reason=reason,
        evidence=evidence,
        duplicate_of=definition.duplicate_of,
    )


def _normalise(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"open", "high", "low", "close", "volume"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"candle frame missing columns: {', '.join(sorted(missing))}")
    out = frame.copy()
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"], utc=True, errors="coerce")
        out = out.sort_values("date")
    elif "ts" in out.columns:
        out["ts"] = pd.to_datetime(out["ts"], utc=True, errors="coerce")
        out = out.sort_values("ts")
    return out.reset_index(drop=True)


def _ema(values: pd.Series, period: int) -> pd.Series:
    return values.astype(float).ewm(span=period, adjust=False).mean()


def _wma(values: pd.Series, period: int) -> pd.Series:
    weights = np.arange(1, period + 1, dtype=float)
    return values.astype(float).rolling(period).apply(lambda raw: float(np.dot(raw, weights) / weights.sum()), raw=True)


def _weekly(daily: pd.DataFrame) -> pd.DataFrame:
    if "date" not in daily.columns:
        raise ValueError("weekly rules require a date column")
    indexed = daily.set_index("date")
    return indexed.resample("W-FRI").agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum")
    ).dropna(subset=["close"]).reset_index()


def _monthly(daily: pd.DataFrame) -> pd.DataFrame:
    if "date" not in daily.columns:
        raise ValueError("monthly rules require a date column")
    indexed = daily.set_index("date")
    return indexed.resample("ME").agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum")
    ).dropna(subset=["close"]).reset_index()


def _quarterly(daily: pd.DataFrame) -> pd.DataFrame:
    if "date" not in daily.columns:
        raise ValueError("quarterly rules require a date column")
    indexed = daily.set_index("date")
    return indexed.resample("QE-DEC").agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum")
    ).dropna(subset=["close"]).reset_index()


def _need(definition: ScannerDefinition, missing: Iterable[str]) -> ScannerResult:
    names = tuple(missing)
    return _result(definition, "DATA_REQUIRED", f"Awaiting required raw data: {', '.join(names)}", required=", ".join(names))


def _daily_momentum_burst(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    if len(d) < 4:
        return _need(definition, ("four completed daily candles",))
    closes = d["close"].astype(float)
    today, day_1, day_2, day_3 = closes.iloc[-1], closes.iloc[-2], closes.iloc[-3], closes.iloc[-4]
    change = (today - day_1) / day_1 * 100 if day_1 else np.nan
    quiet_1 = abs(day_1 - day_2) / day_2 * 100 if day_2 else np.nan
    quiet_2 = abs(day_2 - day_3) / day_3 * 100 if day_3 else np.nan
    passed = bool(today > 40 and change >= 5 and quiet_1 <= 5 and quiet_2 <= 5)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "Fresh +5% move after two <=5% sessions" if passed else "Momentum/quiet-session threshold not met", close=round(today, 2), change_pct=round(change, 2), prior_change_1_pct=round(quiet_1, 2), prior_change_2_pct=round(quiet_2, 2))


def _hourly_ema_coil(hourly: pd.DataFrame | None, daily_close: float, definition: ScannerDefinition) -> ScannerResult:
    if hourly is None or len(hourly) < 100:
        return _need(definition, ("100 completed 1H candles",))
    close = _normalise(hourly)["close"].astype(float)
    e20, e50, e100 = _ema(close, 20).iloc[-1], _ema(close, 50).iloc[-1], _ema(close, 100).iloc[-1]
    tolerance = daily_close * 0.005
    spread = max(abs(e20 - e50), abs(e50 - e100), abs(e20 - e100))
    passed = bool(spread <= tolerance)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "EMA 20/50/100 are within 0.5% of daily close" if passed else "EMA compression exceeds 0.5%", ema20=round(e20, 2), ema50=round(e50, 2), ema100=round(e100, 2), max_spread=round(spread, 2), tolerance=round(tolerance, 2))


def _atr(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    previous = frame["close"].shift(1)
    true_range = pd.concat(
        [frame["high"] - frame["low"], (frame["high"] - previous).abs(), (frame["low"] - previous).abs()],
        axis=1,
    ).max(axis=1)
    return true_range.rolling(period).mean()


def _hourly_squeeze_breakout(hourly: pd.DataFrame | None, market_cap_cr: float | None, definition: ScannerDefinition) -> ScannerResult:
    if market_cap_cr is None:
        return _need(definition, ("market_cap_cr",))
    if hourly is None or len(hourly) < 20:
        return _need(definition, ("20 completed 1H candles",))
    frame = _normalise(hourly)
    bands = bollinger_bands(frame["close"].astype(float), 20, 2.0)
    atr14 = _atr(frame, 14)
    width = float(bands["bb_upper"].iloc[-1] - bands["bb_lower"].iloc[-1])
    threshold = float(atr14.iloc[-1] * 2)
    if pd.isna(width) or pd.isna(threshold):
        return _need(definition, ("completed Bollinger(20) and ATR(14) history",))
    passed = bool(width <= threshold and market_cap_cr >= 5_000)
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "Hourly Bollinger width is within 2 × ATR(14) and market-cap requirement passes" if passed else "Hourly squeeze width or market-cap requirement not met",
        market_cap_cr=market_cap_cr,
        upper_band=round(float(bands["bb_upper"].iloc[-1]), 2),
        lower_band=round(float(bands["bb_lower"].iloc[-1]), 2),
        band_width=round(width, 2),
        atr14=round(float(atr14.iloc[-1]), 2),
        max_band_width=round(threshold, 2),
    )


def _chatgpt_hourly_bo(hourly: pd.DataFrame | None, definition: ScannerDefinition) -> ScannerResult:
    """Verbatim ChatGPT Hourly BO condition set supplied by the user."""
    if hourly is None or len(hourly) < 50:
        return _need(definition, ("50 completed 1H candles",))
    frame = _normalise(hourly)
    close = frame["close"].astype(float)
    high = frame["high"].astype(float)
    sma20 = close.rolling(20).mean().iloc[-1]
    sma50 = close.rolling(50).mean().iloc[-1]
    rsi14 = rsi(close, 14).iloc[-1]
    latest_close = float(close.iloc[-1])
    latest_high = float(high.iloc[-1])
    high_threshold = max(20.0, latest_high) * 0.95
    if any(pd.isna(value) for value in (sma20, sma50, rsi14)):
        return _need(definition, ("completed hourly SMA(20/50) and RSI(14) history",))
    passed = bool(
        latest_close > sma50
        and sma20 > sma50
        and latest_high >= high_threshold
        and rsi14 > 50
        and rsi14 < 65
        and latest_close > 150
        and latest_close < 2_500
    )
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "ChatGPT Hourly BO conditions pass" if passed else "Hourly SMA, RSI, price, or supplied high condition not met",
        close=round(latest_close, 2),
        high=round(latest_high, 2),
        sma20=round(float(sma20), 2),
        sma50=round(float(sma50), 2),
        rsi14=round(float(rsi14), 2),
        supplied_high_threshold=round(high_threshold, 2),
    )


def _ema10_sma21_crossover(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    """Exact supplied condition: EMA(10) crosses above SMA(21)."""
    if len(d) < 22:
        return _need(definition, ("22 completed daily candles",))
    close = d["close"].astype(float)
    ema10 = _ema(close, 10)
    sma21 = close.rolling(21).mean()
    passed = bool(ema10.iloc[-1] > sma21.iloc[-1] and ema10.iloc[-2] <= sma21.iloc[-2])
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "EMA 10 crossed above SMA 21" if passed else "No fresh EMA 10 / SMA 21 bullish crossover",
        ema10=round(float(ema10.iloc[-1]), 2),
        sma21=round(float(sma21.iloc[-1]), 2),
        prior_ema10=round(float(ema10.iloc[-2]), 2),
        prior_sma21=round(float(sma21.iloc[-2]), 2),
    )


def _revised_abct_system(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    """Exact supplied rule: weekly and prior-month RSI(14) above 60."""
    weekly = _weekly(d)
    monthly = _monthly(d)
    if len(weekly) < 15 or len(monthly) < 16:
        return _need(definition, ("15 completed weekly candles and 16 completed monthly candles",))
    weekly_rsi = rsi(weekly["close"].astype(float), 14)
    monthly_rsi = rsi(monthly["close"].astype(float), 14)
    if pd.isna(weekly_rsi.iloc[-1]) or pd.isna(monthly_rsi.iloc[-2]):
        return _need(definition, ("completed RSI(14) history",))
    daily_volume = float(d["volume"].iloc[-1])
    passed = bool(weekly_rsi.iloc[-1] > 60 and monthly_rsi.iloc[-2] > 60 and daily_volume >= 100_000)
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "Weekly and prior-month RSI(14) are above 60 with required daily volume" if passed else "Weekly RSI, prior-month RSI, or daily-volume threshold not met",
        weekly_rsi14=round(float(weekly_rsi.iloc[-1]), 2),
        prior_month_rsi14=round(float(monthly_rsi.iloc[-2]), 2),
        daily_volume=int(daily_volume),
    )


def _latest_rsi(frame: pd.DataFrame | None) -> float | None:
    """Return the latest completed Wilder RSI(14), without inventing a value."""
    if frame is None or len(frame) < 15:
        return None
    value = rsi(_normalise(frame)["close"].astype(float), 14).iloc[-1]
    return None if pd.isna(value) else float(value)


def _daily_squeeze_breakout(
    d: pd.DataFrame,
    hourly: pd.DataFrame | None,
    minute_15: pd.DataFrame | None,
    minute_5: pd.DataFrame | None,
    definition: ScannerDefinition,
) -> ScannerResult:
    """Transcribe the supplied Daily Squeeze Breakout formula exactly.

    The bullish part is an OR expression. A proved daily/weekly/gap signal is
    therefore a valid match even if intraday history has not been collected.
    Intraday data is only required when it is needed to decide the remaining
    OR branches or the all-timeframe bearish branch.
    """
    if len(d) < 15:
        return _need(definition, ("15 completed daily candles",))

    daily_rsi = _latest_rsi(d)
    if daily_rsi is None:
        return _need(definition, ("completed daily RSI(14) history",))

    today_open = float(d["open"].iloc[-1])
    prior_close = float(d["close"].iloc[-2])
    opening_gap_pct = (today_open / prior_close - 1) * 100 if prior_close else np.nan
    base_evidence: dict[str, float | str | None] = {
        "daily_rsi14": round(daily_rsi, 2),
        "opening_gap_pct": round(float(opening_gap_pct), 2),
        "weekly_rsi14": None,
        "hourly_rsi14": None,
        "rsi_15m": None,
        "rsi_5m": None,
    }

    if daily_rsi > 60 or today_open > prior_close:
        trigger = "daily RSI(14) > 60" if daily_rsi > 60 else "daily open > prior close"
        return _result(definition, "MATCH", f"Daily Squeeze Breakout matched: {trigger}", signal_side="BULLISH", trigger=trigger, **base_evidence)

    weekly = _weekly(d)
    weekly_rsi = _latest_rsi(weekly)
    if weekly_rsi is not None:
        base_evidence["weekly_rsi14"] = round(weekly_rsi, 2)
        if weekly_rsi > 50:
            return _result(definition, "MATCH", "Daily Squeeze Breakout matched: weekly RSI(14) > 50", signal_side="BULLISH", trigger="weekly RSI(14) > 50", **base_evidence)

    hourly_rsi = _latest_rsi(hourly)
    rsi_15m = _latest_rsi(minute_15)
    rsi_5m = _latest_rsi(minute_5)
    base_evidence.update(
        hourly_rsi14=round(hourly_rsi, 2) if hourly_rsi is not None else None,
        rsi_15m=round(rsi_15m, 2) if rsi_15m is not None else None,
        rsi_5m=round(rsi_5m, 2) if rsi_5m is not None else None,
    )
    for label, value in (("1H RSI(14) > 60", hourly_rsi), ("15m RSI(14) > 60", rsi_15m), ("5m RSI(14) > 60", rsi_5m)):
        if value is not None and value > 60:
            return _result(definition, "MATCH", f"Daily Squeeze Breakout matched: {label}", signal_side="BULLISH", trigger=label, **base_evidence)

    missing: list[str] = []
    if weekly_rsi is None:
        missing.append("15 completed weekly candles")
    if hourly_rsi is None:
        missing.append("15 completed 1H candles")
    if rsi_15m is None:
        missing.append("15 completed 15m candles")
    if rsi_5m is None:
        missing.append("15 completed 5m candles")
    if missing:
        return _need(definition, missing)

    bearish = bool(
        daily_rsi < 40
        and hourly_rsi < 40
        and rsi_15m < 40
        and rsi_5m < 40
        and today_open < prior_close
        and weekly_rsi < 50
    )
    if bearish:
        return _result(definition, "MATCH", "Daily Squeeze Breakout matched: supplied all-timeframe bearish branch", signal_side="BEARISH", trigger="all RSI thresholds bearish", **base_evidence)
    return _result(definition, "NO_MATCH", "No supplied bullish OR trigger or all-timeframe bearish branch matched", signal_side="NEUTRAL", **base_evidence)


def _sr_trading_school_a(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    """Verbatim SR Trading School A rule, including its SMA(close, 20) term."""
    weekly = _weekly(d)
    if len(d) < 20 or len(weekly) < 20:
        return _need(definition, ("20 completed daily candles and 20 completed weekly candles",))

    daily_close = d["close"].astype(float)
    weekly_close = weekly["close"].astype(float)
    daily_bands = bollinger_bands(daily_close, 20, 2.0)
    weekly_bands = bollinger_bands(weekly_close, 20, 2.0)
    daily_rsi = rsi(daily_close, 14).iloc[-1]
    weekly_rsi = rsi(weekly_close, 14).iloc[-1]
    daily_sma_close20 = daily_close.rolling(20).mean().iloc[-1]
    daily_upper = daily_bands["bb_upper"].iloc[-1]
    weekly_upper = weekly_bands["bb_upper"].iloc[-1]
    required_values = (daily_rsi, weekly_rsi, daily_sma_close20, daily_upper, weekly_upper)
    if any(pd.isna(value) for value in required_values):
        return _need(definition, ("completed daily and weekly Bollinger/RSI history",))

    today_close = float(daily_close.iloc[-1])
    today_volume = float(d["volume"].iloc[-1])
    passed = bool(
        today_volume > daily_sma_close20
        and today_close > daily_upper
        and today_close > weekly_upper
        and daily_rsi > 60
        and weekly_rsi > 60
    )
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "SR Trading School A conditions pass" if passed else "Volume/SMA(close), Bollinger, or daily/weekly RSI condition not met",
        close=round(today_close, 2),
        volume=round(today_volume, 2),
        sma_close20=round(float(daily_sma_close20), 2),
        daily_upper_bollinger20=round(float(daily_upper), 2),
        weekly_upper_bollinger20=round(float(weekly_upper), 2),
        daily_rsi14=round(float(daily_rsi), 2),
        weekly_rsi14=round(float(weekly_rsi), 2),
    )


def _sr_trading_school_b(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    """Verbatim SR Trading School B multi-timeframe RSI(9) rule."""
    weekly = _weekly(d)
    monthly = _monthly(d)
    if len(d) < 30 or len(weekly) < 30 or len(monthly) < 30:
        return _need(definition, ("30 completed daily, weekly, and monthly candles",))

    daily_rsi = rsi(d["close"].astype(float), 9)
    weekly_rsi = rsi(weekly["close"].astype(float), 9)
    monthly_rsi = rsi(monthly["close"].astype(float), 9)
    daily_wma = _wma(daily_rsi, 21)
    weekly_wma = _wma(weekly_rsi, 21)
    monthly_wma = _wma(monthly_rsi, 21)

    values = (
        daily_rsi.iloc[-1], daily_rsi.iloc[-2], daily_wma.iloc[-1],
        weekly_rsi.iloc[-1], weekly_rsi.iloc[-2], weekly_wma.iloc[-1],
        monthly_rsi.iloc[-1], monthly_rsi.iloc[-2], monthly_wma.iloc[-1],
    )
    if any(pd.isna(value) for value in values):
        return _need(definition, ("completed RSI(9) and RSI-WMA(21) history",))

    passed = bool(
        monthly_wma.iloc[-1] < monthly_rsi.iloc[-1]
        and weekly_wma.iloc[-1] < weekly_rsi.iloc[-1]
        and monthly_rsi.iloc[-1] > monthly_rsi.iloc[-2]
        and weekly_rsi.iloc[-1] > weekly_rsi.iloc[-2]
        and daily_rsi.iloc[-1] > daily_rsi.iloc[-2]
        and daily_rsi.iloc[-1] > 50
        and weekly_rsi.iloc[-1] > 50
        and monthly_rsi.iloc[-1] > 50
        and daily_wma.iloc[-1] < daily_rsi.iloc[-1]
    )
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "SR Trading School B multi-timeframe RSI conditions pass" if passed else "One or more Daily/Weekly/Monthly RSI(9) strength conditions did not pass",
        daily_rsi9=round(float(daily_rsi.iloc[-1]), 2),
        prior_daily_rsi9=round(float(daily_rsi.iloc[-2]), 2),
        daily_rsi9_wma21=round(float(daily_wma.iloc[-1]), 2),
        weekly_rsi9=round(float(weekly_rsi.iloc[-1]), 2),
        prior_weekly_rsi9=round(float(weekly_rsi.iloc[-2]), 2),
        weekly_rsi9_wma21=round(float(weekly_wma.iloc[-1]), 2),
        monthly_rsi9=round(float(monthly_rsi.iloc[-1]), 2),
        prior_monthly_rsi9=round(float(monthly_rsi.iloc[-2]), 2),
        monthly_rsi9_wma21=round(float(monthly_wma.iloc[-1]), 2),
    )


def _conversion(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    """Verbatim Conversion rule using the weekly EMA stack and quarterly close."""
    weekly = _weekly(d)
    quarterly = _quarterly(d)
    if len(weekly) < 200 or len(quarterly) < 3:
        return _need(definition, ("200 completed weekly candles and three quarterly candles",))

    close = weekly["close"].astype(float)
    ema_periods = (20, 50, 100, 150, 200)
    ema_values = {period: float(_ema(close, period).iloc[-1]) for period in ema_periods}
    highest = max(ema_values.values())
    lowest = min(ema_values.values())
    compression_ratio = abs(highest / lowest) if lowest else np.nan
    weekly_close = float(close.iloc[-1])
    close_two_quarters_ago = float(quarterly["close"].iloc[-3])
    if pd.isna(compression_ratio):
        return _need(definition, ("completed weekly EMA history",))
    passed = bool(
        compression_ratio <= 1.3
        and weekly_close > highest
        and close_two_quarters_ago > 20
    )
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "Conversion conditions pass" if passed else "Weekly EMA compression, EMA-stack breakout, or two-quarter price-floor condition not met",
        weekly_close=round(weekly_close, 2),
        ema20=round(ema_values[20], 2),
        ema50=round(ema_values[50], 2),
        ema100=round(ema_values[100], 2),
        ema150=round(ema_values[150], 2),
        ema200=round(ema_values[200], 2),
        ema_compression_ratio=round(float(compression_ratio), 4),
        close_two_quarters_ago=round(close_two_quarters_ago, 2),
    )


def _npc_scan(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    """Verbatim NPC Scan daily pullback / expansion formula."""
    if len(d) < 100:
        return _need(definition, ("100 completed daily candles",))
    close = d["close"].astype(float)
    volume = d["volume"].astype(float)
    turnover = close * volume
    atr1 = _atr(d, 1).iloc[-1]
    atr20 = _atr(d, 20).iloc[-1]
    atr100 = _atr(d, 100).iloc[-1]
    turnover_sma50 = turnover.rolling(50).mean().iloc[-1]
    turnover_sma100 = turnover.rolling(100).mean().iloc[-1]
    volume_sma20 = volume.rolling(20).mean().iloc[-1]
    volume_sma100 = volume.rolling(100).mean().iloc[-1]
    today_low = float(d["low"].iloc[-1])
    today_high = float(d["high"].iloc[-1])
    lower_60_threshold = today_low + (today_high - today_low) * 0.6
    values = (atr1, atr20, atr100, turnover_sma50, turnover_sma100, volume_sma20, volume_sma100)
    if any(pd.isna(value) for value in values):
        return _need(definition, ("completed turnover, volume, and ATR history",))
    passed = bool(
        close.iloc[-1] < close.iloc[-2]
        and turnover_sma50 > 700_000_000
        and turnover_sma100 > 700_000_000
        and (atr1 > 1.2 * atr20 or atr1 > 1.2 * atr100)
        and (volume.iloc[-1] > 1.2 * volume_sma20 or volume.iloc[-1] > 1.2 * volume_sma100)
        and close.iloc[-1] < lower_60_threshold
    )
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "NPC Scan conditions pass" if passed else "Down-day, turnover, ATR, volume, or lower-range-close condition not met",
        close=round(float(close.iloc[-1]), 2),
        prior_close=round(float(close.iloc[-2]), 2),
        turnover_sma50=round(float(turnover_sma50), 2),
        turnover_sma100=round(float(turnover_sma100), 2),
        atr1=round(float(atr1), 2),
        atr20=round(float(atr20), 2),
        atr100=round(float(atr100), 2),
        volume=round(float(volume.iloc[-1]), 2),
        volume_sma20=round(float(volume_sma20), 2),
        volume_sma100=round(float(volume_sma100), 2),
        lower_60_threshold=round(lower_60_threshold, 2),
    )


def _vcp_tight(d: pd.DataFrame, market_cap_cr: float | None, definition: ScannerDefinition) -> ScannerResult:
    """Verbatim 09-10-2026 VCP Tight / RVB-band compression rule.

    This is intentionally a *compression* scan, not an RVB breakout: the
    Chartink source does not require a close above the upper band.
    """
    if market_cap_cr is None:
        return _need(definition, ("market_cap_cr",))
    if len(d) < 51:
        return _need(definition, ("51 completed daily candles",))

    close = d["close"].astype(float)
    ema20 = _ema(close, 20)
    deviation = _ema((close - ema20).abs(), 20)
    upper = _ema(pd.Series(np.maximum(close, ema20 + deviation), index=close.index), 20)
    lower = _ema(pd.Series(np.minimum(close, ema20 - deviation), index=close.index), 20)
    ema9, ema21, ema51 = _ema(close, 9), _ema(close, 21), _ema(close, 51)

    upper_flat_4 = bool((upper.iloc[-4:] <= upper.shift(1).iloc[-4:]).all())
    lower_rising_4 = bool((lower.iloc[-4:] >= lower.shift(1).iloc[-4:]).all())
    band_width_pct = (upper.iloc[-1] / lower.iloc[-1] - 1) * 100 if lower.iloc[-1] else np.nan
    ema_inside_band = bool(
        max(ema9.iloc[-1], ema21.iloc[-1], ema51.iloc[-1]) <= upper.iloc[-1]
        and min(ema9.iloc[-1], ema21.iloc[-1], ema51.iloc[-1]) >= lower.iloc[-1]
    )
    passed = bool(
        market_cap_cr >= 800
        and upper_flat_4
        and lower_rising_4
        and band_width_pct <= 5
        and ema_inside_band
    )
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "VCP Tight compression conditions pass" if passed else "Market-cap, four-day band squeeze, width, or EMA-containment requirement not met",
        market_cap_cr=market_cap_cr,
        upper_band=round(float(upper.iloc[-1]), 2),
        lower_band=round(float(lower.iloc[-1]), 2),
        band_width_pct=round(float(band_width_pct), 2),
        upper_flat_4=upper_flat_4,
        lower_rising_4=lower_rising_4,
        ema9=round(float(ema9.iloc[-1]), 2),
        ema21=round(float(ema21.iloc[-1]), 2),
        ema51=round(float(ema51.iloc[-1]), 2),
        ema_inside_band=ema_inside_band,
    )


def _vcp_sunil_gurjar(d: pd.DataFrame, market_cap_cr: float | None, definition: ScannerDefinition) -> ScannerResult:
    """Verbatim 09-10-2026 weekly-range / daily-trend template rule."""
    if market_cap_cr is None:
        return _need(definition, ("market_cap_cr",))
    weekly = _weekly(d)
    if len(d) < 200 or len(weekly) < 52:
        return _need(definition, ("200 completed daily candles and 52 completed weekly candles",))

    close = d["close"].astype(float)
    sma50, sma200 = close.rolling(50).mean(), close.rolling(200).mean()
    high_52w = weekly["high"].astype(float).rolling(52).max().iloc[-1]
    highest_weekly_low_52w = weekly["low"].astype(float).rolling(52).max().iloc[-1]
    today = close.iloc[-1]
    passed = bool(
        today >= high_52w * 0.75
        and today >= highest_weekly_low_52w
        and today >= 30
        and market_cap_cr <= 30_000
        and today > sma200.iloc[-1]
        and today > sma50.iloc[-1]
        and sma50.iloc[-1] > sma200.iloc[-1]
        and today <= 3_000
    )
    return _result(
        definition,
        "MATCH" if passed else "NO_MATCH",
        "VCP Scanner by Sunil Gurjar conditions pass" if passed else "52-week range, market-cap, price, or SMA trend-template requirement not met",
        market_cap_cr=market_cap_cr,
        close=round(float(today), 2),
        high_52w=round(float(high_52w), 2),
        highest_weekly_low_52w=round(float(highest_weekly_low_52w), 2),
        sma50=round(float(sma50.iloc[-1]), 2),
        sma200=round(float(sma200.iloc[-1]), 2),
    )


def _weekly_trend_template(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    weekly = _weekly(d)
    if len(d) < 21 or len(weekly) < 51:
        return _need(definition, ("51 completed weekly candles and 21 daily candles",))
    c = weekly["close"].astype(float)
    e13, e26, sma40, sma50 = _ema(c, 13), _ema(c, 26), c.rolling(40).mean(), c.rolling(50).mean()
    high50, low50 = weekly["high"].rolling(50).max().iloc[-1], weekly["low"].rolling(50).min().iloc[-1]
    wma8, sma8 = _wma(c, 8).iloc[-1], c.rolling(8).mean().iloc[-1]
    today = float(d["close"].iloc[-1])
    # The cross-timeframe term is transcribed as written: EMA13 from 20
    # completed daily bars ago compared with EMA26 from 20 completed weekly
    # bars ago.  It is unusual but must not be silently "corrected".
    daily_ema13_20_ago = _ema(d["close"].astype(float), 13).iloc[-21]
    passed = bool(
        e13.iloc[-1] > e26.iloc[-1] > sma50.iloc[-1]
        and sma40.iloc[-1] > sma40.iloc[-6]
        and today >= low50 * 1.3
        and today >= high50 * 0.75
        and daily_ema13_20_ago > e26.iloc[-21]
        and sma40.iloc[-6] > sma40.iloc[-11]
        and today > d["close"].astype(float).rolling(50).mean().iloc[-1]
        and (wma8 - sma8) * 6 / 29 < 0.5
        and today > 10
    )
    return _result(definition, "MATCH" if passed else "NO_MATCH", "Weekly trend-template conditions pass" if passed else "One or more weekly trend-template conditions fail", close=round(today, 2), ema13=round(e13.iloc[-1], 2), ema26=round(e26.iloc[-1], 2), sma50=round(sma50.iloc[-1], 2), low50_x_130=round(low50 * 1.3, 2), high50_x_075=round(high50 * 0.75, 2))


def _volume_breakout_21d(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    if len(d) < 23:
        return _need(definition, ("23 completed daily candles",))
    close, volume = d["close"].astype(float), d["volume"].astype(float)
    previous_high = close.iloc[-22:-1].max()
    prior_high = close.iloc[-23:-2].max()
    base_low = close.iloc[-22:-1].min()
    avg_volume = volume.iloc[-22:-1].mean()
    today, previous = close.iloc[-1], close.iloc[-2]
    passed = bool(today > previous_high and previous <= prior_high and base_low >= previous_high * 0.7 and volume.iloc[-1] > avg_volume * 1.5 and today >= 10)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "Fresh 21-day breakout with 1.5x volume" if passed else "Fresh 21-day breakout / base / volume threshold not met", close=round(today, 2), trigger=round(previous_high, 2), base_low=round(base_low, 2), volume_multiple=round(volume.iloc[-1] / avg_volume, 2) if avg_volume else None)


def _session_momentum(d: pd.DataFrame, minute_15: pd.DataFrame | None, minute_5: pd.DataFrame | None, market_cap_cr: float | None, definition: ScannerDefinition) -> ScannerResult:
    if market_cap_cr is None:
        return _need(definition, ("market_cap_cr",))
    if minute_15 is None or minute_5 is None:
        return _need(definition, ("15m_session", "5m_session"))
    m15, m5 = _normalise(minute_15), _normalise(minute_5)
    if len(m15) < 22 or len(m5) < 74 or len(d) < 6:
        return _need(definition, ("15m candles 1-22, 5m candles 1-74, six daily candles"))
    first_15_open, first_5_open = float(m15["open"].iloc[0]), float(m5["open"].iloc[0])
    move15 = max(float(m15["close"].iloc[i - 1]) / first_15_open - 1 for i in range(19, 23)) * 100
    move5 = max(float(m5["close"].iloc[i - 1]) / first_5_open - 1 for i in range(67, 75)) * 100
    today_volume, prior_sma5 = float(d["volume"].iloc[-1]), float(d["volume"].iloc[-6:-1].mean())
    passed = bool(market_cap_cr >= 300 and today_volume >= prior_sma5 * 1.1 and move15 >= 7 and move5 >= 3)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "Session momentum thresholds pass" if passed else "Market-cap, volume, 15m, or 5m threshold not met", market_cap_cr=market_cap_cr, volume_multiple=round(today_volume / prior_sma5, 2) if prior_sma5 else None, best_15m_move_pct=round(move15, 2), best_5m_move_pct=round(move5, 2))


def _liquid_inside_bar(d: pd.DataFrame, definition: ScannerDefinition) -> ScannerResult:
    if len(d) < 2:
        return _need(definition, ("two completed daily candles",))
    now, previous = d.iloc[-1], d.iloc[-2]
    passed = bool(now["high"] < previous["high"] and now["low"] > previous["low"] and now["volume"] > 100_000 and now["close"] > 100)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "Liquid inside bar" if passed else "Inside-bar / volume / price-floor requirement not met", close=round(float(now["close"]), 2), volume=int(now["volume"]), prior_high=round(float(previous["high"]), 2), prior_low=round(float(previous["low"]), 2))


def _ema20_microstructure(d: pd.DataFrame, market_cap_cr: float | None, buyer_initiated_trades: int | None, seller_initiated_trades: int | None, definition: ScannerDefinition) -> ScannerResult:
    missing = [name for name, value in (("market_cap_cr", market_cap_cr), ("buyer_initiated_trades", buyer_initiated_trades), ("seller_initiated_trades", seller_initiated_trades)) if value is None]
    if missing:
        return _need(definition, missing)
    if len(d) < 50:
        return _need(definition, ("50 completed daily candles",))
    close, volume = d["close"].astype(float), d["volume"].astype(float)
    change = (close.iloc[-1] / close.iloc[-2] - 1) * 100
    passed = bool(close.iloc[-1] > _ema(close, 20).iloc[-1] and -4.5 <= change <= 4.5 and close.iloc[-1] > 30 and buyer_initiated_trades >= 200 and seller_initiated_trades >= 200 and volume.rolling(50).mean().iloc[-1] >= 10_000 and market_cap_cr > 1)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "Exact 20 EMA (Chartink) conditions pass" if passed else "EMA20, change, buyer/seller, liquidity, or market-cap threshold not met", close=round(close.iloc[-1], 2), change_pct=round(change, 2), buyer_initiated_trades=buyer_initiated_trades, seller_initiated_trades=seller_initiated_trades, market_cap_cr=market_cap_cr)


def _three_week_tight(d: pd.DataFrame, market_cap_cr: float | None, definition: ScannerDefinition) -> ScannerResult:
    if market_cap_cr is None:
        return _need(definition, ("market_cap_cr",))
    weekly = _weekly(d)
    if len(d) < 64 or len(weekly) < 3:
        return _need(definition, ("three completed weekly candles and three months daily history",))
    c = weekly["close"].astype(float)
    three_week_range = (c.iloc[-3:].max() / c.iloc[-3:].min() - 1) * 100
    low_3m = d["low"].astype(float).iloc[-64:].min()
    volume50 = d["volume"].astype(float).rolling(50).mean().iloc[-1]
    today = float(d["close"].iloc[-1])
    passed = bool(today > 30 and today >= low_3m * 1.3 and three_week_range <= 3.01 and market_cap_cr > 1 and volume50 >= 10_000)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "Three-week tight close conditions pass" if passed else "Three-week range, distance-from-low, or liquidity threshold not met", close=round(today, 2), three_week_range_pct=round(three_week_range, 2), three_month_low=round(low_3m, 2), market_cap_cr=market_cap_cr, sma50_volume=round(volume50, 2))


def _trend_template_250d(d: pd.DataFrame, market_cap_cr: float | None, reference_33489_ok: bool | None, definition: ScannerDefinition) -> ScannerResult:
    missing = [name for name, value in (("market_cap_cr", market_cap_cr), ("chartink_reference_33489", reference_33489_ok)) if value is None]
    if missing:
        return _need(definition, missing)
    if len(d) < 250:
        return _need(definition, ("250 completed daily candles",))
    close, high, volume = d["close"].astype(float), d["high"].astype(float), d["volume"].astype(float)
    e10, e20, e50, volume_e20 = _ema(close, 10), _ema(close, 20), _ema(close, 50), _ema(volume, 20)
    close_change = close.pct_change().iloc[-5:] * 100
    high250 = high.iloc[-250:].max()
    passed = bool(close.iloc[-1] >= high250 * 0.8 and e10.iloc[-1] > e20.iloc[-1] > e50.iloc[-1] and not bool((close_change >= 3).any()) and volume_e20.iloc[-1] > 50_000 and close.iloc[-1] > 20 and market_cap_cr > 200 and reference_33489_ok)
    return _result(definition, "MATCH" if passed else "NO_MATCH", "250-day trend-template conditions pass" if passed else "Trend, extension, liquidity, or external-reference condition not met", close=round(close.iloc[-1], 2), high_250=round(high250, 2), percent_from_high=round((close.iloc[-1] / high250 - 1) * 100, 2), ema10=round(e10.iloc[-1], 2), ema20=round(e20.iloc[-1], 2), ema50=round(e50.iloc[-1], 2), market_cap_cr=market_cap_cr, reference_33489_ok=reference_33489_ok)


def evaluate_external_scanners(
    daily: pd.DataFrame,
    *,
    hourly: pd.DataFrame | None = None,
    minute_15: pd.DataFrame | None = None,
    minute_5: pd.DataFrame | None = None,
    market_cap_cr: float | None = None,
    buyer_initiated_trades: int | None = None,
    seller_initiated_trades: int | None = None,
    reference_33489_ok: bool | None = None,
    scanner_ids: Iterable[str] | None = None,
) -> tuple[ScannerResult, ...]:
    """Evaluate all supplied formulas without modifying a scan source.

    ``minute_15``/``minute_5`` must contain one ordered trading session.
    Chartink's ``[=n]`` syntax is transcribed as the session's one-based
    candle number, not a rolling offset: ``[=1]`` is opening candle,
    ``[=19]`` is the nineteenth candle, and so on.
    """
    d = _normalise(daily)
    definitions = {item.scanner_id: item for item in SCANNER_DEFINITIONS}
    by_id = {
        "custom_01_daily_momentum_burst": _daily_momentum_burst(d, definitions["custom_01_daily_momentum_burst"]),
        "custom_02_hourly_ema_coil": _hourly_ema_coil(hourly, float(d["close"].iloc[-1]), definitions["custom_02_hourly_ema_coil"]),
        "custom_04_weekly_trend_template": _weekly_trend_template(d, definitions["custom_04_weekly_trend_template"]),
        "custom_05_21d_volume_breakout": _volume_breakout_21d(d, definitions["custom_05_21d_volume_breakout"]),
        "custom_07_session_momentum": _session_momentum(d, minute_15, minute_5, market_cap_cr, definitions["custom_07_session_momentum"]),
        "custom_08_inside_bar_liquid": _liquid_inside_bar(d, definitions["custom_08_inside_bar_liquid"]),
        "custom_09_ema20_microstructure": _ema20_microstructure(d, market_cap_cr, buyer_initiated_trades, seller_initiated_trades, definitions["custom_09_ema20_microstructure"]),
        "custom_10_three_week_tight": _three_week_tight(d, market_cap_cr, definitions["custom_10_three_week_tight"]),
        "custom_11_250d_trend_template": _trend_template_250d(d, market_cap_cr, reference_33489_ok, definitions["custom_11_250d_trend_template"]),
        "custom_12_vcp_tight": _vcp_tight(d, market_cap_cr, definitions["custom_12_vcp_tight"]),
        "custom_13_vcp_sunil_gurjar": _vcp_sunil_gurjar(d, market_cap_cr, definitions["custom_13_vcp_sunil_gurjar"]),
        "custom_14_ema10_sma21_crossover": _ema10_sma21_crossover(d, definitions["custom_14_ema10_sma21_crossover"]),
        "custom_15_revised_abct_system": _revised_abct_system(d, definitions["custom_15_revised_abct_system"]),
        "custom_16_hourly_squeeze_breakout": _hourly_squeeze_breakout(hourly, market_cap_cr, definitions["custom_16_hourly_squeeze_breakout"]),
        "custom_17_daily_squeeze_breakout": _daily_squeeze_breakout(d, hourly, minute_15, minute_5, definitions["custom_17_daily_squeeze_breakout"]),
        "custom_18_sr_trading_school_a": _sr_trading_school_a(d, definitions["custom_18_sr_trading_school_a"]),
        "custom_19_sr_trading_school_b": _sr_trading_school_b(d, definitions["custom_19_sr_trading_school_b"]),
        "custom_20_conversion": _conversion(d, definitions["custom_20_conversion"]),
        "custom_21_npc_scan": _npc_scan(d, definitions["custom_21_npc_scan"]),
        "custom_22_chatgpt_hourly_bo": _chatgpt_hourly_bo(hourly, definitions["custom_22_chatgpt_hourly_bo"]),
    }
    alias = definitions["custom_06_21d_volume_breakout_alias"]
    rule_05 = by_id["custom_05_21d_volume_breakout"]
    by_id[alias.scanner_id] = ScannerResult(alias.scanner_id, alias.label, rule_05.status, alias.timeframe, f"Alias of rule 05. {rule_05.reason}", rule_05.evidence, duplicate_of=alias.duplicate_of)
    if scanner_ids is None:
        return tuple(by_id[item.scanner_id] for item in SCANNER_DEFINITIONS)
    wanted = set(scanner_ids)
    unknown = wanted - set(definitions)
    if unknown:
        raise ValueError(f"Unknown formula scanner id: {', '.join(sorted(unknown))}")
    return tuple(by_id[item.scanner_id] for item in SCANNER_DEFINITIONS if item.scanner_id in wanted)
