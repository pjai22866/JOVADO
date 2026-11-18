"""Closed-candle price action and Radar eligibility for a Sector Rotation alert."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal, InvalidOperation
from statistics import mean
from types import SimpleNamespace
from urllib.parse import quote

import httpx
from sqlalchemy import select, text

from app.db.models.intraday_candle import IntradayCandle
from app.db.models.nse_symbols import NseSymbol
from app.db.models.prices import Price
from app.domains.technical_screener.hourly import read_complete_minute_bars
from app.domains.technical_screener.ohlc import reference_dates, valid_ohlc
from app.domains.technical_screener.vwap import VWAP_INTERVAL, evaluate_session_vwap
from app.engines.data.upstox.candles import (
    INTRADAY_CANDLE_URL, NotConnectedError, _auth_headers, _parse_candles,
)
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_radar import opportunity_radar
from app.services.market_data_freshness import INDIA_TIME
from app.services.opening_range_sync import OPENING_RANGE_SETTLE_DELAY, OPENING_RANGE_TIMEFRAME

MAJOR_INDICES = ("Nifty 50", "Nifty Bank", "Nifty Midcap 100", "Nifty Smallcap 250")


def price_action(bars, *, traded):
    """Evaluate the window ending on the snapshot's latest closed 15-minute bar."""
    latest_three = bars[-3:]
    result = {"streak": None, "close_trend": None, "move_pct": None,
              "opening": None, "level": None, "vwap": None}
    if len(latest_three) == 3 and all(latest_three):
        closes = [bar.close for bar in latest_three]
        if all(bar.close > bar.open for bar in latest_three):
            result["streak"] = "3 Green"
            if closes[0] < closes[1] < closes[2]:
                result["close_trend"] = "Rising closes"
        elif all(bar.close < bar.open for bar in latest_three):
            result["streak"] = "3 Red"
            if closes[0] > closes[1] > closes[2]:
                result["close_trend"] = "Falling closes"
        else:
            result["streak"] = "Mixed"
        if result["streak"] != "Mixed":
            result["move_pct"] = float(100 * (closes[-1] / latest_three[0].open - 1))

    if len(bars) >= 2 and bars[0] and all(bars[-2:]):
        opening, previous, latest = bars[0], *bars[-2:]
        high, low = opening.high, opening.low
        if latest.close > high and previous.close <= high:
            result["opening"], result["level"] = "OR High Break", float(high)
        elif latest.close < low and previous.close >= low:
            result["opening"], result["level"] = "OR Low Break", float(low)
        elif low <= latest.close <= high and previous.close > high:
            result["opening"], result["level"] = "Failed OR High Break", float(high)
        elif low <= latest.close <= high and previous.close < low:
            result["opening"], result["level"] = "Failed OR Low Break", float(low)
        else:
            result["opening"] = "—"

    if traded:
        above = evaluate_session_vwap(bars, cross_above=True)
        if above["status"] == "MATCH":
            result["vwap"] = "VWAP Reclaim"
        elif above["status"] == "NO_MATCH":
            below = evaluate_session_vwap(bars, cross_above=False)
            result["vwap"] = "VWAP Loss" if below["status"] == "MATCH" else "—"
    return result


def stock_bars(db, symbols, windows, now):
    histories = defaultdict(dict)
    if not symbols or not windows:
        return histories
    candle = IntradayCandle
    query = select(candle.symbol, candle.ts, candle.open, candle.high, candle.low, candle.close, candle.volume).where(
        candle.symbol.in_(symbols), candle.ts.in_(windows), candle.timeframe == OPENING_RANGE_TIMEFRAME,
        candle.source == "upstox_v3", candle.fetched_at <= now,
        candle.fetched_at >= candle.ts + VWAP_INTERVAL + OPENING_RANGE_SETTLE_DELAY,
        candle.volume >= 0, candle.volume < float("inf"),
    )
    for row in db.execute(query):
        if bar := valid_ohlc(row):
            histories[row.symbol][row.ts] = bar
    incomplete = [symbol for symbol in symbols if len(histories[symbol]) < len(windows)]
    if incomplete:
        read_complete_minute_bars(db, incomplete, windows, now, histories,
                                  duration=VWAP_INTERVAL, allow_zero_volume=True)
    return histories


def provider_bars(db, keys, windows, *, traded):
    if not windows:
        return {}
    try:
        headers = _auth_headers(db)
    except NotConnectedError:
        return {}
    expected = set(windows)
    with httpx.Client(headers=headers, timeout=4) as client, ThreadPoolExecutor(max_workers=8) as pool:
        def read(item):
            name, key = item
            url = INTRADAY_CANDLE_URL.format(instrument_key=quote(key, safe=""), unit="minutes", interval=15)
            try:
                rows = _parse_candles(client.get(url))
                bars = {}
                duplicates = set()
                for row in rows:
                    stamp = row["ts"]
                    if stamp in expected:
                        if stamp in bars:
                            duplicates.add(stamp)
                        bars[stamp] = valid_ohlc(SimpleNamespace(**{
                            field: Decimal(str(row[field])) for field in ("open", "high", "low", "close")
                        }, volume=Decimal(str(row["volume"])) if traded else None))
                return name, {stamp: bar for stamp, bar in bars.items() if stamp not in duplicates}
            except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, InvalidOperation):
                return name, {}

        return dict(pool.map(read, keys.items()))


def rotation_radar(db, stocks, day):
    eligible = set()
    checked = set()
    try:
        dates = reference_dates(day, 20)
    except ValueError:
        return opportunity_radar(stocks, eligible=eligible, limit=6), {"checked": 0}
    liquid = {row["symbol"]: row["price"] for row in stocks
              if (row.get("turnover_proxy") or 0) >= 10_000_000 and (row.get("price") or 0) > 0}
    if liquid:
        closes = defaultdict(list)
        query = select(Price.symbol, Price.close).where(
            Price.symbol.in_(liquid), Price.date.in_(dates), Price.close > 0, Price.close < float("inf"),
        )
        for symbol, close in db.execute(query):
            closes[symbol].append(close)
        for symbol, values in closes.items():
            if len(values) == len(dates):
                checked.add(symbol)
                if liquid[symbol] > mean(values):
                    eligible.add(symbol)
    return opportunity_radar(stocks, eligible=eligible, limit=6), {
        "checked": len(checked), "pending": len(liquid) - len(checked), "baseline": dates[-1].isoformat(),
    }


def collect_price_action(db, sectors, snapshot, session, now):
    stamp = quote_timestamp(snapshot["quote_as_of"]).astimezone(INDIA_TIME)
    opened = session.opens_at
    closed = min(stamp, now - OPENING_RANGE_SETTLE_DELAY, session.closes_at)
    count = max(0, (closed - opened) // VWAP_INTERVAL)
    windows = [opened + i * VWAP_INTERVAL for i in range(count)]
    symbols = sorted({row["symbol"] for sector in sectors for row in sector.get("stocks", [])})
    names = list(dict.fromkeys([*MAJOR_INDICES, *(sector["name"] for sector in sectors)]))
    stocks = stock_bars(db, symbols, windows, now)
    index_keys = dict(db.execute(text("""
        SELECT index_name, upstox_instrument_key FROM india.indices
        WHERE index_name=ANY(:names) AND upstox_instrument_key IS NOT NULL
    """), {"names": names}).all()) if windows else {}
    indices = provider_bars(db, index_keys, windows, traded=False) if index_keys else {}
    missing = [symbol for symbol in symbols if len(stocks[symbol]) < count]
    if missing:
        keys = dict(db.execute(select(NseSymbol.symbol, NseSymbol.upstox_instrument_key).where(
            NseSymbol.symbol.in_(missing), NseSymbol.upstox_instrument_key.is_not(None),
        )).all())
        for symbol, provider in provider_bars(db, keys, windows, traded=True).items():
            for stamp, bar in provider.items():
                if bar and bar.volume.is_finite() and bar.volume >= 0:
                    stocks[symbol].setdefault(stamp, bar)
    return {
        "through": (windows[-1] + VWAP_INTERVAL).isoformat() if windows else None,
        "streak_start": windows[-3].isoformat() if count >= 3 else None,
        "indices": [
            {"name": name, **price_action([indices.get(name, {}).get(t) for t in windows], traded=False)}
            for name in names
        ],
        "stocks": {
            symbol: price_action([stocks[symbol].get(t) for t in windows], traded=True)
            for symbol in symbols
        },
    }


def fno_membership(symbols, day):
    from app.services.equity_session_membership import ArchivedMembershipResolver
    from app.services.home_market_sources import _master

    if not symbols:
        return {}
    archived = ArchivedMembershipResolver()
    sample = archived(next(iter(symbols)), day).eligible
    if sample is not None:
        return {symbol: archived(symbol, day).eligible for symbol in symbols}
    if day != datetime.now(INDIA_TIME).date():
        return {}
    try:
        members = {str(row["underlying_symbol"]).strip().upper() for row in _master("NSE")
                   if row.get("segment") == "NSE_FO" and row.get("underlying_type") == "EQUITY"
                   and row.get("underlying_symbol")}
    except (httpx.HTTPError, OSError, ValueError, TypeError, AttributeError):
        return {}
    return {symbol: symbol in members for symbol in symbols} if 100 <= len(members) <= 2000 else {}
