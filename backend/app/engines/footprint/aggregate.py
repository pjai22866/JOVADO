"""POC / VAH / VAL / delta / CVD aggregation, master prompt sec 9.

Methodological note (not in the master prompt verbatim, but a direct
consequence of using 1-minute OHLCV as the finest available granularity
instead of raw tick/LTQ data, per sec 25): each intrabar contributes its
ENTIRE volume to a single price row -- the row containing that intrabar's
CLOSE price -- rather than being distributed across the bar's own
high/low range. A true tick-level footprint would place each individual
trade at its own exact price; that requires raw LTQ observations we don't
have historically (Upstox has no tick archive), so precision here is
bounded by intrabar granularity, exactly as sec 4/23 anticipates ("the
deeper into history, the higher the intrabar interval used, and the less
precise the footprint becomes").

"Max positive/negative delta" (sec 9) follows standard footprint-chart
convention: the peak and trough of the RUNNING cumulative delta (CVD)
within the session, not a single bar's delta -- this is what lets two
sessions with the same final delta be told apart by how they got there
(sec 3's whole point: a red candle can still show heavy buy pressure
mid-session even if it closes negative).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from app.engines.footprint.classify import Label
from app.engines.footprint.rows import bucket_price


@dataclass
class LevelResult:
    price_level: float
    buy_volume: float
    sell_volume: float

    @property
    def total_volume(self) -> float:
        return self.buy_volume + self.sell_volume

    @property
    def delta(self) -> float:
        return self.buy_volume - self.sell_volume

    @property
    def buy_pct(self) -> float:
        return (self.buy_volume / self.total_volume * 100) if self.total_volume else 0.0

    @property
    def sell_pct(self) -> float:
        return (self.sell_volume / self.total_volume * 100) if self.total_volume else 0.0


@dataclass
class FootprintResult:
    levels: dict[float, LevelResult]
    row_size: float
    buy_volume: float
    sell_volume: float
    delta: float
    delta_pct: float
    poc: float
    vah: float
    val: float
    value_area_volume: float
    value_area_pct: float
    session_cvd: float
    max_positive_delta: float
    max_negative_delta: float


def _build_levels(closes: Sequence[float], volumes: Sequence[float], labels: Sequence[Label], row_size: float) -> dict[float, LevelResult]:
    levels: dict[float, LevelResult] = {}
    for close, volume, label in zip(closes, volumes, labels):
        price_level = bucket_price(close, row_size)
        level = levels.setdefault(price_level, LevelResult(price_level, 0.0, 0.0))
        if label == "buy":
            level.buy_volume += volume
        else:
            level.sell_volume += volume
    return levels


def _value_area(levels: dict[float, LevelResult], poc: float, total_volume: float, value_area_pct: float) -> tuple[float, float, float]:
    sorted_prices = sorted(levels.keys())
    poc_idx = sorted_prices.index(poc)
    lo = hi = poc_idx
    included_volume = levels[sorted_prices[poc_idx]].total_volume
    target = total_volume * value_area_pct / 100

    while included_volume < target and (lo > 0 or hi < len(sorted_prices) - 1):
        vol_below = levels[sorted_prices[lo - 1]].total_volume if lo > 0 else -1.0
        vol_above = levels[sorted_prices[hi + 1]].total_volume if hi < len(sorted_prices) - 1 else -1.0
        if vol_above >= vol_below:
            hi += 1
            included_volume += levels[sorted_prices[hi]].total_volume
        else:
            lo -= 1
            included_volume += levels[sorted_prices[lo]].total_volume

    return sorted_prices[lo], sorted_prices[hi], included_volume


def aggregate_footprint(
    closes: Sequence[float],
    volumes: Sequence[float],
    labels: Sequence[Label],
    row_size: float,
    value_area_pct: float = 70.0,
) -> FootprintResult:
    if not closes:
        raise ValueError("aggregate_footprint requires at least one intrabar")

    levels = _build_levels(closes, volumes, labels, row_size)

    buy_volume = sum(l.buy_volume for l in levels.values())
    sell_volume = sum(l.sell_volume for l in levels.values())
    total_volume = buy_volume + sell_volume
    delta = buy_volume - sell_volume
    delta_pct = (delta / total_volume * 100) if total_volume else 0.0

    poc = max(levels.values(), key=lambda l: l.total_volume).price_level
    val, vah, value_area_volume = _value_area(levels, poc, total_volume, value_area_pct)

    cvd = 0.0
    max_positive_delta = 0.0
    max_negative_delta = 0.0
    for volume, label in zip(volumes, labels):
        cvd += volume if label == "buy" else -volume
        max_positive_delta = max(max_positive_delta, cvd)
        max_negative_delta = min(max_negative_delta, cvd)

    return FootprintResult(
        levels=levels,
        row_size=row_size,
        buy_volume=buy_volume,
        sell_volume=sell_volume,
        delta=delta,
        delta_pct=delta_pct,
        poc=poc,
        vah=vah,
        val=val,
        value_area_volume=value_area_volume,
        value_area_pct=value_area_pct,
        session_cvd=cvd,
        max_positive_delta=max_positive_delta,
        max_negative_delta=max_negative_delta,
    )
