"""Continuous candle-size chart data for the Indices tile-grid drilldown
panel's QuickLookChart. Replaces the earlier "1D=today-only,
1W/1M=fixed-recent-window" model -- each candle size now shows a deep,
continuous, pannable/zoomable history, matching Stock Profile's
PriceChart and TradingView's own convention (redesign approved
2026-08-21, see the plan file's build brief for the live-tested evidence
this is based on).

Candle sizes and depth -- bounded-but-deep, not literal max Upstox
retention. Live-tested this session: Upstox actually retains 4+ years of
5-min/1H data (the per-request "1 month"/"1 quarter" limits in
candles.py are a chunking requirement, not a retention wall) and a
single unchunked request covers 6 years of daily index candles. The
depths below are a deliberate rendering/payload choice, not a data
ceiling:
  15m -> 45 days  (~1,600 bars, chunked Upstox fetch)
  1h -> 2 years   (~3,100 bars, chunked Upstox fetch)
  1d -> full available history (~7yr stock via india.prices / ~6yr index
        via a single Upstox request)
  1w/1m -> resampled from the 1d fetch (resample_ohlcv, no extra request)

Chunking reuses upstox_backfill.py's own proven `_chunk_windows()` --
not its surrounding job/checkpoint/retry machinery, which is shaped for
a background batch job writing to Postgres, not a live request-response.
A failed chunk here degrades the whole response honestly (available:
False) rather than serving partial/gapped data with no indication, or
retry-storming Upstox.

EMA(9/20/50/200)/rolling-VWAP(20)/Bollinger(20,2) are computed for STOCK
responses only, on every candle size -- reusing the exact same pure
indicator functions get_chart_series() already calls for PriceChart, not
a second implementation. Indices don't get these: VWAP needs volume (an
index has none of its own), and EMA/Bollinger weren't asked for on the
index side.

Response shape:
{"available": True, "bars": [{"date","open","high","low","close",
  "ema_9"?,"ema_20"?,"ema_50"?,"ema_200"?,"vwap"?,"bb_upper"?,"bb_mid"?,
  "bb_lower"?}], "source": "upstox_live"|"prices"}
or {"available": False, "reason": "not_connected"|"not_available"}
-- never an exception for the "no data" case, so the frontend can show
an honest disabled/faded candle-size toggle instead of erroring.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import text

from app.db.base import SessionLocal, engine
from app.engines.data.jobs.upstox_backfill import _chunk_windows
from app.engines.data.upstox.candles import NotConnectedError, fetch_historical_candles, fetch_intraday_candles
from app.engines.indicators.bollinger import bollinger_bands
from app.engines.indicators.ema import ema
from app.engines.indicators.vwap import rolling_vwap
from app.engines.research.stock_profile import fmt_date, load_price_history, resample_ohlcv

# unit/interval/depth-days/chunk-days per intraday candle size -- chunk
# sizes match upstox_backfill.py's own TIMEFRAME_SPECS safe margins (28
# days for minutes<=15, 80 days for hours), reused rather than re-derived.
_INTRADAY_SPECS = {
    # 5m replaced by 15m as the exposed QuickLookChart button (2026-08-22)
    # -- TAOS's own S/R config, and now trend_analyzer.py's, is tuned for
    # 15m specifically, not 5m; this also makes QuickLookChart's own candle
    # sizes match trend_analyzer.py's _TIMEFRAMES 1:1 (15m/1h/1d/1w/1m),
    # which the S/R cross-timeframe confluence overlay depends on.
    "15m": {"unit": "minutes", "interval": "15", "depth_days": 45, "chunk_days": 28},
    "1h": {"unit": "hours", "interval": "1", "depth_days": 730, "chunk_days": 80},
}
_DAILY_DEPTH_DAYS = 6 * 365  # matches what was actually confirmed live for indices; Upstox just returns less if a symbol has shorter real history


def _fmt_bar_date(v, *, intraday: bool) -> str:
    # Intraday sizes (5m/1h) need the real time-of-day preserved for the
    # frontend's UTCTimestamp conversion. Daily-granularity sizes (1d/1w/1m)
    # need a bare "yyyy-mm-dd" -- lightweight-charts' business-day-string
    # path rejects anything with a time/offset component (confirmed live
    # in an earlier round: Upstox's daily candles come back midnight-
    # anchored with a real IST offset, e.g. "2026-08-20T00:00:00+05:30",
    # which crashed the chart). fmt_date() is stock_profile.py's own
    # proven fix for this exact bug class -- reused here, applied
    # defensively to every daily call site rather than only the one
    # previously observed broken.
    if intraday:
        return v.isoformat() if hasattr(v, "isoformat") else str(v)
    return fmt_date(v)


def _upstox_bars_to_df(bars: list[dict]) -> pd.DataFrame:
    """Normalizes Upstox's dict-list (ts/open/high/low/close/volume) into
    a DataFrame with a DATE column, ascending order -- Upstox returns
    latest-first (confirmed live), and both setData() and every rolling
    indicator window need ascending."""
    if not bars:
        return pd.DataFrame(columns=["DATE", "open", "high", "low", "close", "volume"])
    df = pd.DataFrame(bars).rename(columns={"ts": "DATE"})
    return df.sort_values("DATE").reset_index(drop=True)


def _compute_indicator_fields(df: pd.DataFrame) -> list[dict]:
    """Same functions and same parameters get_chart_series() already uses
    for PriceChart's own overlay toggles -- reused directly, not
    reimplemented. Requires open/high/low/close/volume columns."""
    ema9, ema20, ema50, ema200 = ema(df["close"], 9), ema(df["close"], 20), ema(df["close"], 50), ema(df["close"], 200)
    vwap_series = rolling_vwap(df, 20)
    bb = bollinger_bands(df["close"], 20, 2.0)

    def _r(series: pd.Series, i: int) -> float | None:
        val = series.iloc[i]
        return round(float(val), 2) if pd.notna(val) else None

    return [
        {
            "ema_9": _r(ema9, i),
            "ema_20": _r(ema20, i),
            "ema_50": _r(ema50, i),
            "ema_200": _r(ema200, i),
            "vwap": _r(vwap_series, i),
            "bb_upper": _r(bb["bb_upper"], i),
            "bb_mid": _r(bb["bb_mid"], i),
            "bb_lower": _r(bb["bb_lower"], i),
        }
        for i in range(len(df))
    ]


def _bars_from_df(df: pd.DataFrame, *, intraday: bool, with_indicators: bool) -> list[dict]:
    if len(df) == 0:
        return []
    df = df.reset_index(drop=True)
    indicators = _compute_indicator_fields(df) if with_indicators else None
    out = []
    has_volume = "volume" in df.columns
    for i, row in df.iterrows():
        bar = {
            "date": _fmt_bar_date(row["DATE"], intraday=intraday),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            # Not rendered by QuickLookChart itself (no volume pane), but
            # every internal dataframe already carries it (Upstox candles,
            # india.prices, resample_ohlcv's "volume":"sum") -- exposed here
            # rather than dropped so trend_analyzer.py's volume-confirmation
            # check can reuse this fetch layer wholesale instead of a
            # second one.
            "volume": (float(row["volume"]) if has_volume and pd.notna(row["volume"]) else None),
        }
        if indicators is not None:
            bar.update(indicators[i])
        out.append(bar)
    return out


def _fetch_deep_intraday(db, key: str, candle_size: str) -> list[dict]:
    """Historical chunked fetch (oldest-available-in-window up to
    yesterday) + a separate live call for today's still-forming candle --
    the historical endpoint doesn't cover the current day (confirmed
    live), the dedicated intraday endpoint does. No dedup needed: the
    historical fetch is always capped at yesterday, today always comes
    from the intraday call, so the two can't overlap."""
    spec = _INTRADAY_SPECS[candle_size]
    to_date = date.today() - timedelta(days=1)
    from_date = date.today() - timedelta(days=spec["depth_days"])
    bars: list[dict] = []
    for w_from, w_to in _chunk_windows(from_date, to_date, spec["chunk_days"]):
        bars.extend(fetch_historical_candles(db, key, spec["unit"], spec["interval"], w_from, w_to))
    bars.extend(fetch_intraday_candles(db, key, spec["unit"], spec["interval"]))
    return bars


def _fetch_deep_daily_index(db, key: str) -> list[dict]:
    from_date = date.today() - timedelta(days=_DAILY_DEPTH_DAYS)
    to_date = date.today() - timedelta(days=1)
    bars = fetch_historical_candles(db, key, "days", "1", from_date, to_date)
    bars.extend(fetch_intraday_candles(db, key, "days", "1"))
    return bars


def get_index_quicklook_chart(index_name: str, candle_size: str) -> dict:
    with engine.connect() as con:
        key = con.execute(
            text("SELECT upstox_instrument_key FROM india.indices WHERE index_name=:n"), {"n": index_name}
        ).scalar()
    if not key:
        return {"available": False, "reason": "not_available"}

    db = SessionLocal()
    try:
        if candle_size in _INTRADAY_SPECS:
            df = _upstox_bars_to_df(_fetch_deep_intraday(db, key, candle_size))
        elif candle_size == "1d":
            df = _upstox_bars_to_df(_fetch_deep_daily_index(db, key))
        elif candle_size in ("1w", "1m"):
            daily_df = _upstox_bars_to_df(_fetch_deep_daily_index(db, key))
            df = resample_ohlcv(daily_df, "W-FRI" if candle_size == "1w" else "ME") if len(daily_df) > 0 else daily_df
        else:
            return {"available": False, "reason": "not_available"}
    except NotConnectedError:
        return {"available": False, "reason": "not_connected"}
    except Exception:
        return {"available": False, "reason": "not_available"}
    finally:
        db.close()

    bars = _bars_from_df(df, intraday=candle_size in _INTRADAY_SPECS, with_indicators=False)
    if not bars:
        return {"available": False, "reason": "not_available"}
    return {"available": True, "bars": bars, "source": "upstox_live"}


def _merge_today_stock_candle(symbol: str, price_df: pd.DataFrame) -> pd.DataFrame:
    """india.prices never has a row for the still-in-progress today --
    merges in a live still-forming daily candle from Upstox when
    possible. Deliberately swallows any failure here (no key, Upstox not
    connected, a transient error) and returns price_df unchanged rather
    than failing the whole 1D/1W/1M response -- india.prices' historical
    depth is always available regardless of Upstox's connection state,
    the live "today" candle is a bonus on top of it, not a requirement."""
    try:
        with engine.connect() as con:
            key = con.execute(
                text("SELECT upstox_instrument_key FROM india.nse_symbols WHERE symbol=:s"), {"s": symbol}
            ).scalar()
        if not key:
            return price_df
        db = SessionLocal()
        try:
            today_bars = fetch_intraday_candles(db, key, "days", "1")
        finally:
            db.close()
        if not today_bars:
            return price_df
        b = today_bars[0]
        # Built as a plain date (not the raw tz-aware Upstox timestamp) so
        # concatenating with india.prices' own plain-date column can't hit
        # a tz-naive/tz-aware mismatch in pandas -- daily granularity only
        # ever needs the calendar date anyway.
        today_row = pd.DataFrame(
            [{"DATE": date.today(), "open": b["open"], "high": b["high"], "low": b["low"], "close": b["close"], "volume": b["volume"]}]
        )
        return pd.concat([price_df, today_row], ignore_index=True)
    except Exception:
        return price_df


def get_stock_quicklook_chart(symbol: str, candle_size: str) -> dict:
    if candle_size in _INTRADAY_SPECS:
        with engine.connect() as con:
            key = con.execute(
                text("SELECT upstox_instrument_key FROM india.nse_symbols WHERE symbol=:s"), {"s": symbol}
            ).scalar()
        if not key:
            return {"available": False, "reason": "not_available"}

        db = SessionLocal()
        try:
            bars = _fetch_deep_intraday(db, key, candle_size)
        except NotConnectedError:
            return {"available": False, "reason": "not_connected"}
        except Exception:
            return {"available": False, "reason": "not_available"}
        finally:
            db.close()

        df = _upstox_bars_to_df(bars)
        if len(df) == 0:
            return {"available": False, "reason": "not_available"}
        return {"available": True, "bars": _bars_from_df(df, intraday=True, with_indicators=True), "source": "upstox_live"}

    if candle_size not in ("1d", "1w", "1m"):
        return {"available": False, "reason": "not_available"}

    # 1d/1w/1m: india.prices is the base (full local history, ~7 years),
    # with today's still-forming candle merged in live when possible --
    # never Upstox-dependent for the historical part.
    price_df = load_price_history(symbol)
    if len(price_df) == 0:
        return {"available": False, "reason": "not_available"}
    price_df = _merge_today_stock_candle(symbol, price_df)

    if candle_size == "1w":
        df = resample_ohlcv(price_df, "W-FRI")
    elif candle_size == "1m":
        df = resample_ohlcv(price_df, "ME")
    else:
        df = price_df

    bars = _bars_from_df(df, intraday=False, with_indicators=True)
    if not bars:
        return {"available": False, "reason": "not_available"}
    return {"available": True, "bars": bars, "source": "prices"}
