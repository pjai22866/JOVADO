"""Closing-price zones inspired by BabyPips' discretionary S/R lesson.

These explicit causal rules are JOVADO defaults, not a BabyPips indicator.
Advanced structural/strategy reports deliberately remain separate.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Literal

from app.domains.research_v2.contracts import (
    CanonicalMarketSnapshot, ContractModel, DataStatus, MarketTimeframe, TimeframeSnapshot,
)

VERSION = "closing-zones-1.0"


class SimpleZone(ContractModel):
    zone_id: str
    timeframe: MarketTimeframe
    role: Literal["SUPPORT", "RESISTANCE"]
    lower: Decimal
    upper: Decimal
    established_at: datetime
    turning_point_ids: tuple[str, ...]
    state: Literal["ESTABLISHED", "FLIPPED", "AWAITING_RETEST", "RETIRED"] = "ESTABLISHED"
    break_at: datetime | None = None
    retest_at: datetime | None = None
    crosses: int = 0


class SimpleFrame(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    confirmed_through: datetime | None
    last_close: Decimal | None
    bars_used: int
    zones: tuple[SimpleZone, ...] = ()
    support: SimpleZone | None = None
    resistance: SimpleZone | None = None
    reason: str | None = None


class SimpleSupportResistanceReport(ContractModel):
    version: str = VERSION
    snapshot_id: str
    source: str = "https://www.babypips.com/learn/forex/support-and-resistance"
    timeframes: tuple[SimpleFrame, ...]


def analyze_frame(frame: TimeframeSnapshot, instrument_id: str) -> SimpleFrame:
    bars = frame.confirmed_candles
    base = dict(timeframe=frame.timeframe, status=frame.status,
                confirmed_through=frame.confirmed_through, last_close=bars[-1].close if bars else None,
                bars_used=len(bars))
    if frame.status != DataStatus.READY or len(bars) < 9:
        return SimpleFrame(**{**base, "status": frame.status if frame.status != DataStatus.READY else DataStatus.INSUFFICIENT_DATA}, reason="Confirmed, current history is required.")
    radius = 2 if frame.timeframe in (MarketTimeframe.MONTHLY, MarketTimeframe.WEEKLY) else 3
    # Seeds never use future volatility. Once established, bounds stay frozen.
    seeds: list[dict] = []
    zones: list[dict] = []
    ranges: list[Decimal] = []
    last_pivot: dict[str, int] = {}
    for i, bar in enumerate(bars):
        previous = bars[i - 1].close if i else bar.close
        ranges.append(max(bar.high - bar.low, abs(bar.high - previous), abs(bar.low - previous)))
        atr = sum(ranges[-14:]) / Decimal(len(ranges[-14:]))
        for zone in zones:
            if zone["state"] == "RETIRED":
                continue
            # A close must clear the whole band and its frozen buffer.
            side = 1 if bar.close > zone["upper"] + zone["buffer"] else -1 if bar.close < zone["lower"] - zone["buffer"] else 0
            if side and side != zone["side"]:
                zone["crosses"] += 1
                zone["side"] = side
                zone["state"] = "RETIRED" if zone["crosses"] >= 3 else "AWAITING_RETEST"
                zone["break_at"] = bar.end_at
                zone["retest_at"] = None
            elif zone["state"] == "AWAITING_RETEST" and bar.end_at > zone["break_at"]:
                touched = bar.low <= zone["upper"] and bar.high >= zone["lower"]
                rejected = (side == 1 and bar.close > bar.open) or (side == -1 and bar.close < bar.open)
                if touched and rejected:
                    zone["role"] = "SUPPORT" if side == 1 else "RESISTANCE"
                    zone["state"] = "FLIPPED"
                    zone["retest_at"] = bar.end_at
        # A decisively broken first touch cannot later establish a fresh zone.
        seeds = [s for s in seeds if (bar.close >= s["price"] - s["tolerance"] if s["role"] == "SUPPORT" else bar.close <= s["price"] + s["tolerance"])]
        p = i - radius
        if p < radius:
            continue
        price = bars[p].close
        window = bars[p-radius:p+radius+1]
        role = "SUPPORT" if all(price < b.close for b in window if b.candle_id != bars[p].candle_id) else "RESISTANCE" if all(price > b.close for b in window if b.candle_id != bars[p].candle_id) else None
        if role is None:
            continue
        # Overlapping local extrema must not count as independent retests.
        if p - last_pivot.get(role, -100000) <= radius:
            continue
        last_pivot[role] = p
        tolerance = max(atr * Decimal("0.35"), price * Decimal("0.001"))
        # Existing zones collect no new boundary estimates; never resurrect retired zones.
        if any(z["role"] == role and z["state"] != "RETIRED" and z["lower"] <= price <= z["upper"] for z in zones):
            continue
        candidates = [s for s in seeds if s["role"] == role and abs(s["price"] - price) <= min(s["tolerance"], tolerance)]
        if not candidates:
            seeds.append(dict(role=role, price=price, tolerance=tolerance, id=bars[p].candle_id))
            continue
        seed = min(candidates, key=lambda s: abs(s["price"] - price))
        seeds.remove(seed)
        padding = max(atr * Decimal("0.10"), price * Decimal("0.0005"))
        lower, upper = min(seed["price"], price) - padding, max(seed["price"], price) + padding
        # Reject a band already clearly broken by its confirmation candle.
        side = 1 if role == "SUPPORT" else -1
        buffer = atr * Decimal("0.15")
        if (side == 1 and bar.close < lower-buffer) or (side == -1 and bar.close > upper+buffer):
            continue
        identity = f"{VERSION}|{instrument_id}|{frame.timeframe}|{seed['id']}|{bars[p].candle_id}"
        zones.append(dict(zone_id=sha256(identity.encode()).hexdigest(), timeframe=frame.timeframe,
                          role=role, lower=max(Decimal("0.000001"), lower), upper=upper,
                          established_at=bar.end_at, turning_point_ids=(seed["id"], bars[p].candle_id),
                          state="ESTABLISHED", break_at=None, retest_at=None, crosses=0, side=side, buffer=buffer))
    output = tuple(SimpleZone(**{k: v for k, v in z.items() if k not in ("side", "buffer")}) for z in zones)
    close = bars[-1].close
    active = [z for z in output if z.state in ("ESTABLISHED", "FLIPPED")]
    supports = [z for z in active if z.role == "SUPPORT" and z.lower <= close]
    resistances = [z for z in active if z.role == "RESISTANCE" and z.upper >= close]
    support = min(supports, key=lambda z: (max(Decimal(0), close-z.upper), -z.established_at.timestamp()), default=None)
    resistance = min(resistances, key=lambda z: (max(Decimal(0), z.lower-close), -z.established_at.timestamp()), default=None)
    reason = None
    if support and resistance and support.upper >= resistance.lower:
        support = resistance = None
        reason = "Overlapping zones: wait for a clear separation."
    elif not support or not resistance:
        reason = "Two independent nearby turning points have not established a zone on each side."
    return SimpleFrame(**base, zones=output, support=support, resistance=resistance, reason=reason)


def analyze_simple_support_resistance(snapshot: CanonicalMarketSnapshot) -> SimpleSupportResistanceReport:
    return SimpleSupportResistanceReport(snapshot_id=snapshot.snapshot_id, timeframes=tuple(
        analyze_frame(frame, snapshot.instrument.instrument_id) for frame in snapshot.timeframes
    ))
