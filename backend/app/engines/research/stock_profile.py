"""Stock Profile engine logic: overview (trend, delivery, seasonality,
verdict) and chart series. Ported from the Streamlit project's
tabs/stock_profile.py + ui_common.py — trend detection and delivery
metrics logic, reading from Postgres india.prices instead of SQLite.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

import pandas as pd
from sqlalchemy import select, text

from app.db.base import engine
from app.db.models.prices import Price
from app.domains.technical_screener.delivery import regular_delivery_dates, regular_delivery_metrics
from app.engines.indicators.bollinger import bollinger_bands
from app.engines.indicators.ema import ema
from app.engines.indicators.rsi import rsi as wilder_rsi
from app.engines.indicators.vwap import rolling_vwap
from app.engines.research.fo_data import get_oi_summary
from app.engines.research.fundamentals import get_fundamentals
from app.engines.research.legacy_verdict import get_legacy_verdict
from app.engines.research.delivery_snapshot import build_delivery_snapshot
from app.engines.research.index_participation import get_index_participation_snapshot
from app.engines.research.seasonality import get_stock_seasonality
from app.engines.smart_engine.analyzers import InstitutionalScore
from app.engines.smart_engine.cache import get_or_compute_verdict
from app.engines.smart_engine.full_analysis import roll_levels


def load_price_history(symbol: str) -> pd.DataFrame:
    """Full daily price history for `symbol`, ascending by date. Column
    renamed to DATE (not date) to match what the ported Smart Engine /
    analyzer code expects."""
    with engine.connect() as con:
        df = pd.read_sql(
            text("SELECT * FROM india.prices WHERE symbol=:symbol ORDER BY date"),
            con, params={"symbol": symbol})
    return sanitize_imported_price_history(df.rename(columns={"date": "DATE"}))


def sanitize_imported_price_history(df: pd.DataFrame) -> pd.DataFrame:
    """Remove exact carry-forward rows from the imported legacy store.

    The old updater sometimes stamped the prior NSE session onto an exchange
    holiday.  A copied row has the same OHLCV and delivery percentage as the
    immediately preceding row, which is not a new market observation.  Keep
    the rule deliberately narrow: every available market field must match.
    """
    if len(df) < 2:
        return df
    market_fields = [
        name
        for name in ("open", "high", "low", "close", "volume", "deliv_pct")
        if name in df.columns
    ]
    if len(market_fields) < 5:
        return df
    carried = df[market_fields].eq(df[market_fields].shift(1)).all(axis=1)
    cleaned = df.loc[~carried].reset_index(drop=True)
    cleaned.attrs["dropped_duplicate_market_rows"] = int(carried.sum())
    return cleaned


def fmt_date(v) -> str:
    return str(v.date()) if hasattr(v, "date") else str(v)


def detect_trend(df: pd.DataFrame) -> dict:
    """MA20/MA50 alignment. Mirrors ui_common.py::detect_trend."""
    if len(df) < 50:
        return {"direction": None, "ma20": None, "ma50": None}
    ma20 = df["close"].rolling(20).mean().iloc[-1]
    ma50 = df["close"].rolling(50).mean().iloc[-1]
    last = float(df["close"].iloc[-1])
    if pd.isna(ma20) or pd.isna(ma50):
        return {"direction": None, "ma20": None, "ma50": None}
    ma20, ma50 = float(ma20), float(ma50)
    if last > ma50 and ma20 > ma50:
        direction = "UP"
    elif last < ma50 and ma20 < ma50:
        direction = "DOWN"
    else:
        direction = "SIDEWAYS"
    return {"direction": direction, "ma20": round(ma20, 2), "ma50": round(ma50, 2)}


def delivery_metrics(df: pd.DataFrame) -> dict:
    """Stock Profile adapter for the shared dated Delivery Snapshot."""
    snapshot = build_delivery_snapshot(df)
    today = snapshot["today_pct"]
    baseline = snapshot.get("prior_20d_pct")
    return {
        "today_pct": today,
        "avg_5d": snapshot["avg_5d_pct"],
        "avg_20d": baseline,
        "shock": bool(snapshot["vs_own_20d"] is not None and snapshot["vs_own_20d"] >= 1.3),
        "sparkline": snapshot["sparkline"],
        "status": snapshot["status"],
        "data_as_of": snapshot["data_as_of"],
        "price_data_as_of": snapshot["price_data_as_of"],
    }


def _price_participation_trend(change_pct: float | None) -> str:
    """Keep the price label intentionally descriptive, not predictive."""
    if change_pct is None:
        return "UNAVAILABLE"
    if change_pct > 1:
        return "RISING"
    if change_pct < -1:
        return "FALLING"
    return "FLAT"


def get_market_participation(symbol: str) -> dict:
    """Shared delivery/volume/OBV observation for Stock Profile.

    Seasonality and GCD already use ``build_delivery_snapshot``.  This thin
    adapter deliberately returns that exact dated snapshot rather than
    rebuilding similar calculations inside the Stock Profile UI.
    """
    df = load_price_history(symbol)
    if len(df) == 0:
        return {"error": f"No price data for {symbol}"}

    snapshot = build_delivery_snapshot(df)
    price_change = snapshot["obv"]["price_change_20d_pct"]
    volume = snapshot["volume"]
    signal = snapshot["delivery_signal"]
    participation = snapshot["participation"]
    delivery_metrics = {}
    if snapshot["price_data_as_of"]:
        target = pd.Timestamp(snapshot["price_data_as_of"]).date()
        prior = regular_delivery_dates(target)
        query = select(Price.date, Price.volume, Price.deliv_pct, Price.deliv_qty, Price.series).where(
            Price.symbol == symbol, Price.date.in_((*prior, target)),
        )
        with engine.connect() as connection:
            history = {row.date: row for row in connection.execute(query)}
        delivery_metrics = {
            key: float(value) if isinstance(value, Decimal) else value
            for key, value in regular_delivery_metrics(history.get(target), (history.get(day) for day in prior)).items()
        }

    return {
        "symbol": symbol,
        "status": snapshot["status"],
        "reason": snapshot["reason"],
        "data_as_of": snapshot["data_as_of"],
        "price_data_as_of": snapshot["price_data_as_of"],
        "price": {
            "change_20d_pct": price_change,
            "trend": _price_participation_trend(price_change),
        },
        "settlement": snapshot.get("settlement"),
        "delivery": {
            "today_pct": snapshot["today_pct"],
            "avg_5d_pct": snapshot["avg_5d_pct"],
            "avg_20d_pct": snapshot["avg_20d_pct"],
            "five_vs_20d": snapshot["five_vs_20d"],
            "trend": snapshot["baseline_trend"],
            **delivery_metrics,
        },
        "volume": volume,
        "liquidity": snapshot["liquidity"],
        "obv": snapshot["obv"],
        "signal": signal,
        "confidence": participation["confidence"],
        "agreement": participation["confidence"],
        "staircase": participation["delivery"]["staircase"],
        "dry_up": participation["volume"]["dry_up"],
        "participation_note": participation["note"],
        "sparkline": snapshot["sparkline"],
        "index_context": _index_participation_context(symbol, pd.Timestamp(df["DATE"].iloc[-1]).date()),
    }


def _sector_info(symbol: str) -> dict:
    with engine.connect() as con:
        row = con.execute(
            text("SELECT sector, industry FROM india.sectors WHERE symbol=:symbol"),
            {"symbol": symbol},
        ).fetchone()
    if row is None:
        return {"sector": None, "industry": None}
    return {"sector": row.sector, "industry": row.industry}


def _index_participation_context(symbol: str, as_of) -> dict:
    """Read stored market and sector breadth beside this stock's own data.

    It deliberately does not calculate breadth on demand: Index, GCD and
    Stock Research all consume the same dated daily summary.
    """
    sector_index = None
    try:
        with engine.connect() as con:
            sector_index = con.execute(
                text(
                    "SELECT ic.index_name FROM india.index_constituents AS ic "
                    "JOIN india.indices AS i ON i.index_name = ic.index_name "
                    "WHERE ic.symbol = :symbol AND i.category = 'Sector' "
                    "ORDER BY ic.index_name LIMIT 1"
                ),
                {"symbol": symbol},
            ).scalar()
    except Exception:
        sector_index = None
    return {
        "market": get_index_participation_snapshot("Nifty 50", as_of=as_of),
        "sector": get_index_participation_snapshot(str(sector_index), as_of=as_of)
        if sector_index else get_index_participation_snapshot(""),
    }


def _company_name(symbol: str) -> str | None:
    """Display name from JOVADO's local NSE catalogue.

    This is identity metadata only; returning ``None`` keeps the profile
    usable while a fresh database is still building its instrument master.
    """
    with engine.connect() as con:
        row = con.execute(
            text("SELECT name FROM india.nse_symbols WHERE symbol=:symbol"),
            {"symbol": symbol},
        ).fetchone()
    return str(row.name).strip() if row is not None and row.name else None


def _volume_info(df: pd.DataFrame) -> dict:
    vol = df["volume"].dropna()
    if len(vol) == 0:
        return {"today": None, "avg_20d": None, "ratio": None}
    today = float(vol.iloc[-1])
    avg_20d = float(vol.tail(20).mean()) if len(vol) >= 20 else float(vol.mean())
    ratio = round(today / avg_20d, 2) if avg_20d else None
    return {"today": int(today), "avg_20d": int(avg_20d), "ratio": ratio}


# _oi_summary() moved to fo_data.py::get_oi_summary() so it shares
# get_futures_oi_series() instead of its own copy of the query — output
# unchanged, imported above.


def get_overview(symbol: str) -> dict:
    df = load_price_history(symbol)
    if len(df) == 0:
        return {"error": f"No price data for {symbol}"}

    last = df.iloc[-1]
    prev_close = float(df["close"].iloc[-2]) if len(df) >= 2 else None
    close = float(last["close"])
    change_pct = round((close - prev_close) / prev_close * 100, 2) if prev_close else None
    high_52w = float(df["high"].tail(252).max())
    low_52w = float(df["low"].tail(252).min())

    verdict = get_or_compute_verdict(symbol, load_price_history)

    return {
        "symbol": symbol,
        "name": _company_name(symbol),
        "price": {
            "close": close,
            "date": fmt_date(last["DATE"]),
            "change_pct": change_pct,
            "open": float(last["open"]),
            "high": float(last["high"]),
            "low": float(last["low"]),
            "prev_close": prev_close,
            "high_52w": high_52w,
            "low_52w": low_52w,
            "history_sessions": len(df),
        },
        "volume": _volume_info(df),
        "sector": _sector_info(symbol),
        "fundamentals": get_fundamentals(symbol),
        "has_intraday": has_intraday_data(symbol),
        "oi_summary": get_oi_summary(symbol),
        "intraday_action_levels": _intraday_action_levels(symbol, close),
        "hourly_trend": _hourly_trend(symbol),
        "trend": detect_trend(df),
        "weekly_sma_trend": detect_trend(resample_ohlcv(df, "W-FRI")),
        "delivery": {
            **delivery_metrics(df),
            "institutional": InstitutionalScore.compute(df),
        },
        "seasonality": get_stock_seasonality(symbol),
        "verdict": verdict,
        "legacy_verdict": get_legacy_verdict(symbol, df),
    }


_INTRADAY_TIMEFRAMES = {"15m": "15m", "1h": "1h"}


def has_intraday_data(symbol: str) -> bool:
    """True if `symbol` is one of the ~215 F&O-eligible symbols the old
    scanner tracked intraday candles for. Most symbols in the wider
    universe return False — callers must degrade gracefully, not assume
    coverage."""
    with engine.connect() as con:
        row = con.execute(
            text("SELECT 1 FROM india.fo_candles WHERE symbol=:symbol LIMIT 1"),
            {"symbol": symbol},
        ).fetchone()
    return row is not None


def load_intraday_history(symbol: str, timeframe: str) -> pd.DataFrame:
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                "SELECT ts, open, high, low, close, volume FROM india.fo_candles "
                "WHERE symbol=:symbol AND timeframe=:timeframe ORDER BY ts"
            ),
            con, params={"symbol": symbol, "timeframe": timeframe})
    return df.rename(columns={"ts": "DATE"})


def _intraday_action_levels(symbol: str, price: float) -> dict:
    """1H/15m support/resistance, F&O-eligible symbols only (same
    coverage rule as the chart's intraday timeframes and the OI
    mini-card — no live Upstox/yfinance fallback for the rest of the
    universe yet, that's future work). Reuses roll_levels(), the same
    function already computing the Daily/Weekly action_levels — not a
    second implementation.

    Window sizes: 20 bars for 1H (~3 trading days — NSE cash hours give
    ~6.25 1H bars/day) and 40 bars for 15m (~1.5 trading days — ~25
    15m bars/day), both short enough to stay meaningful as an intraday
    reference level rather than washing out into the daily range."""
    if not has_intraday_data(symbol):
        return {"h1": None, "m15": None}

    def _levels(timeframe: str, n: int) -> dict | None:
        df = load_intraday_history(symbol, timeframe)
        if len(df) == 0:
            return None
        return roll_levels(df, price, n)

    return {"h1": _levels("1h", 20), "m15": _levels("15m", 40)}


def _hourly_trend(symbol: str) -> dict | None:
    """1H trend via the same MA20/MA50 alignment as detect_trend(),
    fed 1H OHLC instead of daily — not a new indicator, same function,
    different input. F&O-eligible symbols only, matching the intraday
    coverage rule used everywhere else on this page (chart, OI
    mini-card, intraday action_levels)."""
    if not has_intraday_data(symbol):
        return None
    df = load_intraday_history(symbol, "1h")
    if len(df) == 0:
        return None
    return detect_trend(df)


def resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    d = df.copy()
    # Database drivers return NUMERIC delivery fields as Decimal values.  Cast
    # all OHLCV inputs together before deriving delivery volume, otherwise a
    # Decimal × float calculation fails while an index batch is being built.
    for column in ("open", "high", "low", "close", "volume", "deliv_pct", "deliv_qty"):
        if column in d.columns:
            d[column] = pd.to_numeric(d[column], errors="coerce")
    d["DATE"] = pd.to_datetime(d["DATE"])
    d = d.set_index("DATE")
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    has_deliv = "deliv_pct" in d.columns
    if has_deliv:
        d["deliv_vol"] = d["volume"] * d["deliv_pct"].where(d["deliv_pct"].between(0, 100)) / 100
        if "deliv_qty" in d:
            exact = d["deliv_qty"].where((d["deliv_qty"] >= 0) & (d["deliv_qty"] <= d["volume"]))
            d["deliv_vol"] = exact.combine_first(d["deliv_vol"])
        d.loc[d["volume"].isna() | (d["volume"] <= 0), "deliv_vol"] = float("nan")
    out = d.resample(rule).agg(agg).dropna(subset=["close"])
    if has_deliv:
        grouped_delivery = d["deliv_vol"].resample(rule)
        deliv_vol_sum = grouped_delivery.sum(min_count=1).where(grouped_delivery.count() == grouped_delivery.size())
        vol_sum = d["volume"].resample(rule).sum()
        out["deliv_pct"] = (deliv_vol_sum / vol_sum.replace(0, pd.NA) * 100).reindex(out.index)
        out["deliv_qty"] = deliv_vol_sum.reindex(out.index)
        if "series" in d:
            def period_series(values):
                unique = set(values.dropna().astype(str))
                return next(iter(unique)) if len(unique) == 1 and values.notna().all() else "MIXED" if len(unique) > 1 else None
            out["series"] = d["series"].resample(rule).apply(period_series).reindex(out.index)
    return out.reset_index()


def get_chart_series(symbol: str, timeframe: Literal["1d", "1w", "1m", "15m", "1h"] = "1d") -> dict:
    """OHLCV + RSI(14) + EMA/VWAP/Bollinger overlays + delivery series for
    charting. 1d/1w/1m come from the full daily history in india.prices;
    15m/1h come from india.fo_candles, which only covers the ~215
    F&O-eligible symbols the old scanner tracked — most symbols will get
    a "no intraday data" error here, by design, not a bug."""
    is_intraday = timeframe in _INTRADAY_TIMEFRAMES

    if is_intraday:
        if not has_intraday_data(symbol):
            return {"error": f"No intraday data for {symbol} (F&O-eligible symbols only)"}
        df = load_intraday_history(symbol, _INTRADAY_TIMEFRAMES[timeframe])
        if len(df) == 0:
            return {"error": f"No intraday data for {symbol} (F&O-eligible symbols only)"}
    else:
        df = load_price_history(symbol)
        if len(df) == 0:
            return {"error": f"No price data for {symbol}"}
        if timeframe == "1w":
            df = resample_ohlcv(df, "W-FRI")
        elif timeframe == "1m":
            df = resample_ohlcv(df, "ME")

    df = df.reset_index(drop=True)
    rsi_series = wilder_rsi(df["close"], 14)
    ema9 = ema(df["close"], 9)
    ema20 = ema(df["close"], 20)
    ema50 = ema(df["close"], 50)
    ema200 = ema(df["close"], 200)
    vwap_series = rolling_vwap(df, 20)
    bb = bollinger_bands(df["close"], 20, 2.0)
    records = df.to_dict("records")

    def _r(series: pd.Series, i: int) -> float | None:
        val = series.iloc[i]
        return round(float(val), 2) if pd.notna(val) else None

    def _fmt_ts(v) -> str | int:
        # Intraday bars need a numeric UTCTimestamp (seconds since epoch)
        # — lightweight-charts only accepts a yyyy-mm-dd string or a
        # number for the `time` field, not an arbitrary ISO datetime
        # string (that was the bug: str(v) produced "2026-06-12
        # 03:45:00+00:00", which the chart library rejected outright).
        # Daily/weekly/monthly bars keep the plain date string.
        return int(pd.Timestamp(v).timestamp()) if is_intraday else fmt_date(v)

    series = []
    for i, row in enumerate(records):
        deliv = row.get("deliv_pct")
        series.append({
            "date": _fmt_ts(row["DATE"]),
            "open": float(row["open"]), "high": float(row["high"]),
            "low": float(row["low"]), "close": float(row["close"]),
            "volume": int(row["volume"]) if pd.notna(row["volume"]) else None,
            "deliv_pct": round(float(deliv), 2) if deliv is not None and pd.notna(deliv) else None,
            "rsi": _r(rsi_series, i),
            "ema_9": _r(ema9, i),
            "ema_20": _r(ema20, i),
            "ema_50": _r(ema50, i),
            "ema_200": _r(ema200, i),
            "vwap": _r(vwap_series, i),
            "bb_upper": _r(bb["bb_upper"], i),
            "bb_mid": _r(bb["bb_mid"], i),
            "bb_lower": _r(bb["bb_lower"], i),
        })

    return {"symbol": symbol, "timeframe": timeframe, "series": series}
