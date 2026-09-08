from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.domains.research_v2.contracts import (
    CandleState,
    CanonicalCandle,
    CompletionRatio,
    MarketTimeframe,
    _is_aware,
)


def _decimal(value: object, field_name: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Upstox {field_name} must be numeric") from exc


def _non_negative_int(value: object, field_name: str) -> int:
    try:
        parsed = int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Upstox {field_name} must be an integer") from exc
    if parsed < 0:
        raise ValueError(f"Upstox {field_name} cannot be negative")
    return parsed


def normalize_upstox_candle_row(
    row: Sequence[object],
    *,
    instrument_key: str,
    timeframe: MarketTimeframe,
    state: CandleState,
    period_start: datetime,
    period_end: datetime,
    observed_at: datetime,
    trading_date: date,
    completion_ratio: CompletionRatio,
) -> CanonicalCandle:
    """Normalize Upstox's documented [ts, O, H, L, C, V, OI] row."""

    if len(row) != 7:
        raise ValueError("Upstox candle row must contain timestamp, OHLC, volume, and OI")
    if not instrument_key.strip():
        raise ValueError("instrument_key is required")
    if not _is_aware(period_start) or not _is_aware(period_end) or not _is_aware(observed_at):
        raise ValueError("normalization timestamps must include a timezone")
    try:
        provider_timestamp = datetime.fromisoformat(str(row[0]))
    except ValueError as exc:
        raise ValueError("Upstox candle timestamp must be ISO-8601") from exc
    if not _is_aware(provider_timestamp):
        raise ValueError("Upstox candle timestamp must include a timezone")

    return CanonicalCandle(
        candle_id=f"UPSTOX:{instrument_key}:{timeframe}:{period_start.isoformat()}",
        timeframe=timeframe,
        state=state,
        start_at=period_start,
        end_at=period_end,
        observed_at=observed_at,
        provider_timestamp=provider_timestamp,
        trading_date=trading_date,
        open=_decimal(row[1], "open"),
        high=_decimal(row[2], "high"),
        low=_decimal(row[3], "low"),
        close=_decimal(row[4], "close"),
        volume=_non_negative_int(row[5], "volume"),
        open_interest=_non_negative_int(row[6], "open interest"),
        completion_ratio=completion_ratio,
    )
