"""F&O Data sub-tab engine logic, all sourced from india.fo_oi (NSE
bhavcopy-derived, EOD only - never real-time). Ported from the Streamlit
project's tabs/stock_profile.py SEC 6, with the two shared aggregation
functions (get_futures_oi_series, get_current_expiries_oi) consolidated
into single-source-of-truth helpers rather than each piece re-deriving
its own "nearest expiry per date" selection - the same D026-style
consolidation already used for RSI/OBV. get_futures_oi_series() is also
what smart_engine/analyzers.py::FOAnalyzer and this module's own
get_oi_summary() (the Overview F&O·OI mini-card) both call.

Every symbol-scoped function here degrades to {"available": False} for
the ~2,980 non-F&O-eligible symbols (never a 404) - matches the
established has_intraday_data()/oi_summary() pattern for "only some
symbols have this" data, not an error condition.

ATM IV is deliberately NOT built here - it's Upstox-live-only (no IV/
Greeks in NSE bhavcopy) and stays deferred, same status it already had
in FOAnalyzer's NO_DATA defaults.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from app.db.base import engine

_FUTURES_INSTRUMENTS = ("FUTSTK", "STF", "FUTIDX", "IDF")
_FUTURES_INSTRUMENTS_SQL = "('FUTSTK','STF','FUTIDX','IDF')"
_OPTIONS_INSTRUMENTS_SQL = "('OPTSTK','STO','OPTIDX','IDO')"


def _fmt_date(v) -> str:
    return str(v.date()) if hasattr(v, "date") else str(v)


def is_fo_eligible(symbol: str) -> bool:
    """True if `symbol` has F&O data as of the LATEST date specifically
    (not "any historical row ever") - a symbol recently dropped from F&O
    correctly shows as ineligible instead of using stale historical
    rows. Same gate SEC6 and the now-fixed FOAnalyzer both use."""
    with engine.connect() as con:
        row = con.execute(
            text("SELECT COUNT(*) FROM india.fo_oi WHERE symbol=:symbol "
                 "AND date=(SELECT MAX(date) FROM india.fo_oi)"),
            {"symbol": symbol}).fetchone()
    return bool(row and row[0] > 0)


def get_futures_oi_series(
    symbol: str,
    limit_dates: int | None = None,
    instruments: tuple[str, ...] = _FUTURES_INSTRUMENTS,
    mode: str = "nearest_expiry",
) -> pd.DataFrame:
    """Daily futures OI (+ close, nearest_expiry mode only) for `symbol`.

    mode="nearest_expiry" (default, all 4 futures instruments): one row
    per date - the soonest-expiry contract's own oi/close, the standard
    "the OI" figure traders reference. Feeds FOAnalyzer's oi_buildup/
    oi_price_corr and this module's OI-vs-Price History / OI Buildup
    History.

    mode="total": SUM(oi) across every matching row per date, no close -
    total exposure across all expiries. Reproduces the Overview/Delivery
    F&O·OI mini-card's (get_oi_summary, formerly _oi_summary) existing
    behavior exactly - unchanged output, just routed through the shared
    function instead of its own copy of the query.
    """
    instruments_sql = "(" + ",".join(f"'{i}'" for i in instruments) + ")"
    with engine.connect() as con:
        if mode == "total":
            return pd.read_sql(
                text(f"SELECT date, SUM(oi) AS oi FROM india.fo_oi "
                     f"WHERE symbol=:symbol AND instrument IN {instruments_sql} "
                     f"GROUP BY date ORDER BY date"),
                con, params={"symbol": symbol})

        raw = pd.read_sql(
            text(f"SELECT date, expiry, oi, close FROM india.fo_oi "
                 f"WHERE symbol=:symbol AND instrument IN {instruments_sql} "
                 f"AND expiry >= date ORDER BY date DESC, expiry ASC, instrument ASC"),
            con, params={"symbol": symbol})

    if len(raw) == 0:
        return raw
    nearest = raw.drop_duplicates(subset="date", keep="first")
    nearest = nearest.sort_values("date", ascending=False)
    if limit_dates is not None:
        nearest = nearest.head(limit_dates)
    return nearest.reset_index(drop=True)


def get_current_expiries_oi(symbol: str, n_expiries: int = 3) -> pd.DataFrame:
    """Latest-date snapshot across the nearest N futures expiries -
    feeds the Futures OI Buildup KPI row, the expiry table, and
    Rollover (all three need this "today, up to N expiries" shape)."""
    with engine.connect() as con:
        latest_date = con.execute(
            text(f"SELECT MAX(date) FROM india.fo_oi WHERE symbol=:symbol "
                 f"AND instrument IN {_FUTURES_INSTRUMENTS_SQL}"),
            {"symbol": symbol}).scalar()
        if latest_date is None:
            return pd.DataFrame()
        return pd.read_sql(
            text(f"SELECT date, expiry, instrument, oi, chg_oi, close, volume FROM india.fo_oi "
                 f"WHERE symbol=:symbol AND date=:latest_date "
                 f"AND instrument IN {_FUTURES_INSTRUMENTS_SQL} AND expiry>=:latest_date "
                 f"ORDER BY expiry ASC LIMIT :n"),
            con, params={"symbol": symbol, "latest_date": latest_date, "n": n_expiries})


def _classify_buildup(price_chg_pct: float, oi_chg_pct: float) -> tuple[str, str]:
    from app.domains.research_v2.fno_context import _positioning, DEFAULT_FNO_CONTEXT_CONFIG
    signal = _positioning(price_chg_pct, oi_chg_pct, DEFAULT_FNO_CONTEXT_CONFIG).value
    meanings = {
        "LONG_BUILDUP": "Price and OI increased materially",
        "SHORT_BUILDUP": "Price decreased while OI increased materially",
        "SHORT_COVERING": "Price increased while OI decreased materially",
        "LONG_UNWINDING": "Price and OI decreased materially",
        "MIXED": "Only one change is material",
        "NO_MATERIAL_CHANGE": "Price and OI changes are below materiality thresholds",
    }
    return signal, meanings[signal]


def get_futures_oi_buildup(symbol: str) -> dict:
    """Latest-day futures OI buildup signal, up to 3 nearest expiries.
    Compares the front-month contract's OI/close against that SAME
    contract's own previous-date values (not just "any earlier futures
    row", which could silently mix expiries - the same imprecision
    fixed in FOAnalyzer)."""
    cur = get_current_expiries_oi(symbol, n_expiries=3)
    if len(cur) == 0:
        return {"available": False}

    front = cur.iloc[0]
    from app.domains.fno_metrics import previous_exchange_session, futures_changes
    day = front["date"]
    previous_day = previous_exchange_session(day)
    if previous_day is None:
        return {"available": False, "reason": "Verified previous exchange session unavailable."}
    with engine.connect() as con:
        previous = con.execute(text(
            "SELECT close,oi FROM india.fo_oi WHERE symbol=:symbol AND expiry=:expiry "
            "AND instrument=:instrument AND date=:previous"),
            {"symbol": symbol, "expiry": front["expiry"], "instrument": front["instrument"],
             "previous": previous_day}).mappings().first()
    if (previous is None or previous["close"] is None or previous["oi"] is None
            or float(previous["close"]) <= 0 or float(previous["oi"]) <= 0
            or pd.isna(front["close"]) or float(front["close"]) <= 0
            or pd.isna(front["oi"]) or float(front["oi"]) < 0):
        return {"available": False, "as_of": str(day), "expiry": _fmt_date(front["expiry"]),
                "reason": "Same-contract price/OI baseline for the previous exchange session is unavailable."}
    oi = float(front["oi"])
    changes = futures_changes(front["close"], previous["close"], oi, previous["oi"])
    price_chg_pct, oi_chg_pct = changes["price_change_pct"], changes["oi_change_pct"]
    signal = changes["group"]
    _, interpretation = _classify_buildup(
        (float(front["close"]) / float(previous["close"]) - 1) * 100,
        float((oi / float(previous["oi"]) - 1) * 100))

    expiries = [
        {
            "expiry": _fmt_date(row["expiry"]),
            "close": float(row["close"]) if pd.notna(row["close"]) else None,
            "oi": int(row["oi"]) if pd.notna(row["oi"]) else None,
            "chg_oi": int(row["chg_oi"]) if pd.notna(row["chg_oi"]) else None,
            "volume": int(row["volume"]) if pd.notna(row["volume"]) else None,
        }
        for _, row in cur.iterrows()
    ]

    return {
        "available": True, "as_of": str(day), "previous_session": str(previous_day),
        "expiry": _fmt_date(front["expiry"]), "signal": signal, "interpretation": interpretation,
        "price_change_pct": price_chg_pct, "oi_change_pct": oi_chg_pct,
        "oi": int(oi), "volume": int(front["volume"]) if pd.notna(front["volume"]) else None,
        "expiries": expiries,
    }


def get_rollover(symbol: str) -> dict:
    cur = get_current_expiries_oi(symbol, n_expiries=2)
    if len(cur) < 2:
        return {"available": False}

    cur_exp, next_exp = cur.iloc[0], cur.iloc[1]
    if pd.isna(cur_exp["oi"]) or pd.isna(next_exp["oi"]):
        return {"available": False}
    cur_oi = float(cur_exp["oi"])
    next_oi = float(next_exp["oi"])
    total = cur_oi + next_oi
    if min(cur_oi, next_oi) < 0 or total <= 0:
        return {"available": False}
    rollover_pct = round(next_oi / total * 100, 2)

    if rollover_pct >= 80:
        signal = "STRONG"
    elif rollover_pct >= 65:
        signal = "NORMAL"
    elif rollover_pct >= 50:
        signal = "WEAK"
    else:
        signal = "VERY_WEAK"

    return {
        "available": True, "rollover_pct": rollover_pct, "signal": signal,
        "current_expiry": _fmt_date(cur_exp["expiry"]), "current_oi": int(cur_oi),
        "next_expiry": _fmt_date(next_exp["expiry"]), "next_oi": int(next_oi),
    }


def get_options_snapshot(symbol: str) -> dict:
    """Shared, dated EOD option report; futures closes are never called spot."""
    from app.domains.option_metrics import eod_option_snapshot
    with engine.connect() as con:
        latest_date = con.execute(text(
            f"SELECT MAX(date) FROM india.fo_oi WHERE symbol=:symbol "
            f"AND instrument IN {_OPTIONS_INSTRUMENTS_SQL}"), {"symbol": symbol}).scalar()
        if latest_date is None:
            return {"available": False}
        rows = con.execute(text(
            f"SELECT expiry,strike,option_type,oi,close FROM india.fo_oi "
            f"WHERE symbol=:symbol AND date=:day AND instrument IN {_OPTIONS_INSTRUMENTS_SQL}"),
            {"symbol": symbol, "day": latest_date}).mappings().all()
        spot = con.execute(text("SELECT close FROM india.prices WHERE symbol=:symbol AND date=:day"),
                           {"symbol": symbol, "day": latest_date}).scalar()
    report = eod_option_snapshot(latest_date, rows, symbol=symbol)
    if report is None:
        return {"available": False, "reason": "Missing or invalid paired option-chain data."}
    chain = report["chain"]
    ce = [{"strike": r["strike"], "oi": r["call"]["oi"]} for r in chain if "oi" in r["call"]]
    pe = [{"strike": r["strike"], "oi": r["put"]["oi"]} for r in chain if "oi" in r["put"]]
    spot_f = float(spot) if spot is not None and float(spot) > 0 else None
    return {**report, "spot": spot_f, "pcr_signal": None,
            "drift_to_max_pain_pct": round((report["max_pain"] / spot_f - 1) * 100, 2)
                if report["max_pain"] is not None and spot_f else None,
            "top_ce": sorted(ce, key=lambda r: (-r["oi"], r["strike"]))[:5],
            "top_pe": sorted(pe, key=lambda r: (-r["oi"], r["strike"]))[:5],
            "oi_by_strike": {"ce": ce, "pe": pe}}


_BULLISH_BUILDUP_SIGNALS = {"LONG_BUILDUP", "SHORT_COVERING"}
_BEARISH_BUILDUP_SIGNALS = {"SHORT_BUILDUP", "LONG_UNWINDING"}
_PCR_MIN_HISTORY = 20
_PCR_EXTREME_HIGH_PCTL = 85
_PCR_EXTREME_LOW_PCTL = 15


def _pcr_extremity(symbol: str) -> dict:
    """Where today's PCR ranks within THIS stock's own history. Fixed
    thresholds (such as 1.3/0.7) don't transfer to individual stocks - confirmed
    empirically: 7 sampled F&O stocks never touched 1.3 across ~90 days
    of history, and several sit below 0.7 more often than not (their own
    median was already under 0.7). Percentile rank against the stock's
    own distribution instead. days=252 just returns whatever's actually
    available (currently ~90 days, the fo_oi options history ceiling) -
    scales up automatically as more history accumulates."""
    hist = get_pcr_history(symbol, days=252)
    series = hist.get("series", [])
    if len(series) < _PCR_MIN_HISTORY:
        return {"extreme": None, "pcr": None, "n": len(series)}

    today_pcr = series[-1]["pcr"]
    values = [d["pcr"] for d in series]
    percentile = sum(1 for v in values if v <= today_pcr) / len(values) * 100

    extreme = None
    if percentile >= _PCR_EXTREME_HIGH_PCTL:
        extreme = "HIGH"
    elif percentile <= _PCR_EXTREME_LOW_PCTL:
        extreme = "LOW"

    return {"extreme": extreme, "pcr": today_pcr, "n": len(values)}


def _rollover_clause(rollover: dict) -> str:
    if not rollover.get("available"):
        return ""
    pct = rollover["rollover_pct"]
    if rollover["signal"] in ("STRONG", "NORMAL"):
        return f" Rollover {rollover['signal'].lower()} ({pct:.0f}%) — positioning carrying into the next series."
    return f" Rollover weak ({pct:.0f}%) — conviction may not carry into the next series."


def _build_fo_summary(futures_buildup: dict, rollover: dict, symbol: str) -> dict:
    """Two-leg vote: OI buildup (always present when available) + PCR
    (present only when it's at a per-stock extreme - the middle of a
    stock's own range is noise, not a neutral vote, mirroring how
    delivery_summary()'s Breakout leg is excluded entirely rather than
    counted neutral when there isn't enough to say). Rollover is a
    conviction/timing qualifier appended to the sentence, not a vote -
    it has no inherent bullish/bearish direction of its own."""
    oi_signal = futures_buildup.get("signal") if futures_buildup.get("available") else None
    oi_dir = (
        "BULLISH" if oi_signal in _BULLISH_BUILDUP_SIGNALS
        else "BEARISH" if oi_signal in _BEARISH_BUILDUP_SIGNALS
        else "NEUTRAL" if oi_signal in {"NEUTRAL", "MIXED", "NO_MATERIAL_CHANGE"}
        else None
    )
    oi_interpretation = futures_buildup.get("interpretation")
    oi_stats = (
        f"OI {futures_buildup['oi_change_pct']:+.1f}%, price {futures_buildup['price_change_pct']:+.1f}%"
        if futures_buildup.get("available") else None
    )

    pcr_info = _pcr_extremity(symbol)
    pcr_dir = "BULLISH" if pcr_info["extreme"] == "HIGH" else "BEARISH" if pcr_info["extreme"] == "LOW" else None
    pcr_clause = ""
    if pcr_dir is not None:
        direction = "high" if pcr_dir == "BULLISH" else "low"
        contrarian = "bullish" if pcr_dir == "BULLISH" else "bearish"
        pcr_clause = f"PCR at a {pcr_info['n']}-day {direction} ({pcr_info['pcr']:.2f}, contrarian {contrarian})"

    rollover_clause = _rollover_clause(rollover)

    if oi_dir is None and pcr_dir is None:
        return {
            "headline": "Not enough data",
            "sentence": f"Not enough data — no OI buildup or PCR signal available yet.{rollover_clause}",
            "tone": "neutral",
        }

    if oi_dir is None or oi_dir == "NEUTRAL":
        if pcr_dir is None:
            return {
                "headline": "Neutral",
                "sentence": f"Neutral — no strong directional signal from OI buildup or PCR today.{rollover_clause}",
                "tone": "neutral",
            }
        word = "bullish" if pcr_dir == "BULLISH" else "bearish"
        headline = f"Weak {word} lean"
        oi_part = "OI buildup is flat" if oi_dir == "NEUTRAL" else "No OI buildup signal"
        return {
            "headline": headline,
            "sentence": f"{headline} — {oi_part}, but {pcr_clause}.{rollover_clause}",
            "tone": "up" if pcr_dir == "BULLISH" else "down",
        }

    word = "bullish" if oi_dir == "BULLISH" else "bearish"
    if pcr_dir is None:
        headline = f"{word.capitalize()} bias"
        return {
            "headline": headline,
            "sentence": f"{headline} — {oi_interpretation} ({oi_stats}).{rollover_clause}",
            "tone": "up" if oi_dir == "BULLISH" else "down",
        }

    if pcr_dir == oi_dir:
        headline = f"Aligned {word}"
        return {
            "headline": headline,
            "sentence": f"{headline} — {oi_interpretation} ({oi_stats}), and {pcr_clause}.{rollover_clause}",
            "tone": "up" if oi_dir == "BULLISH" else "down",
        }

    headline = "Conflicting"
    return {
        "headline": headline,
        "sentence": (
            f"{headline} — {oi_interpretation} ({oi_stats}), but {pcr_clause} "
            f"— the options market isn't confirming.{rollover_clause}"
        ),
        "tone": "neutral",
    }


def get_fo_snapshot(symbol: str) -> dict:
    """Combines Futures OI Buildup + Options snapshot (PCR/Max Pain/
    Chain/Distribution) + Rollover - everything "today"-scoped, cheap,
    shown together at the top of the F&O Data sub-tab."""
    if not is_fo_eligible(symbol):
        return {"available": False, "symbol": symbol}
    futures_buildup = get_futures_oi_buildup(symbol)
    rollover = get_rollover(symbol)
    return {
        "available": True,
        "symbol": symbol,
        "summary": _build_fo_summary(futures_buildup, rollover, symbol),
        "futures_buildup": futures_buildup,
        "options": get_options_snapshot(symbol),
        "rollover": rollover,
    }


def get_oi_summary(symbol: str) -> dict:
    """Overview/Delivery F&O·OI mini-card data - moved here from
    stock_profile.py::_oi_summary() so it shares get_futures_oi_series()
    instead of its own copy of the query. Output unchanged."""
    df = get_futures_oi_series(symbol, instruments=("STF",), mode="total")
    if len(df) == 0:
        return {"available": False}

    dates = df["date"].tolist()
    oi = df["oi"].astype(float).tolist()
    latest = oi[-1]
    change_5d = round((latest - oi[-6]) / oi[-6] * 100, 2) if len(oi) >= 6 and oi[-6] else None
    change_20d = round((latest - oi[-21]) / oi[-21] * 100, 2) if len(oi) >= 21 and oi[-21] else None

    return {
        "available": True,
        "as_of": _fmt_date(dates[-1]),
        "latest_oi": int(latest),
        "change_5d_pct": change_5d,
        "change_20d_pct": change_20d,
        "sparkline": [{"date": _fmt_date(d), "oi": int(v)} for d, v in zip(dates[-25:], oi[-25:])],
    }


def get_oi_price_history(symbol: str, days: int = 60) -> dict:
    df = get_futures_oi_series(symbol, limit_dates=days, mode="nearest_expiry")
    if len(df) == 0:
        return {"available": False, "series": []}
    df = df.sort_values("date")
    series = [
        {
            "date": _fmt_date(r["date"]),
            "total_oi": int(r["oi"]) if pd.notna(r["oi"]) else None,
            "close": float(r["close"]) if pd.notna(r["close"]) else None,
        }
        for _, r in df.iterrows()
    ]
    return {"available": True, "series": series}


def get_pcr_history(symbol: str, days: int = 30) -> dict:
    from app.domains.option_metrics import eod_option_snapshot
    with engine.connect() as con:
        df = pd.read_sql(text(
            f"SELECT date,expiry,strike,option_type,oi FROM india.fo_oi "
            f"WHERE symbol=:symbol AND instrument IN {_OPTIONS_INSTRUMENTS_SQL}"),
            con, params={"symbol": symbol})
    series = []
    for day, group in df.groupby("date") if len(df) else []:
        report = eod_option_snapshot(day, group.to_dict("records"), symbol=symbol, include_max_pain=False)
        if report and report["pcr"] is not None:
            series.append({"date": _fmt_date(day), "pcr": report["pcr"]})
    series = sorted(series, key=lambda row: row["date"])[-days:]
    return {"available": bool(series), "series": series}


def get_oi_buildup_history(symbol: str, days: int = 30) -> dict:
    df = get_futures_oi_series(symbol, mode="nearest_expiry")
    if len(df) == 0:
        return {"available": False, "series": []}

    df = df.sort_values("date").reset_index(drop=True)
    df["prev_close"] = df["close"].shift(1).where(df["expiry"] == df["expiry"].shift(1))
    df["prev_oi"] = df["oi"].shift(1).where(df["expiry"] == df["expiry"].shift(1))
    df["price_chg_pct"] = (df["close"] - df["prev_close"]) / df["prev_close"] * 100
    df["oi_chg_pct"] = (df["oi"] - df["prev_oi"]) / df["prev_oi"] * 100
    from app.domains.fno_metrics import previous_exchange_session
    previous_dates = df["date"].shift(1)
    expected_dates = df["date"].map(previous_exchange_session)
    df = df[previous_dates == expected_dates]
    df = df.replace([float("inf"), float("-inf")], float("nan"))
    df = df.dropna(subset=["price_chg_pct", "oi_chg_pct"]).tail(days)

    series = []
    for _, r in df.iterrows():
        signal, _ = _classify_buildup(float(r["price_chg_pct"]), float(r["oi_chg_pct"]))
        series.append({
            "date": _fmt_date(r["date"]), "close": float(r["close"]),
            "oi": int(r["oi"]), "price_chg_pct": round(float(r["price_chg_pct"]), 2),
            "oi_chg_pct": round(float(r["oi_chg_pct"]), 2), "signal": signal,
        })
    return {"available": len(series) > 0, "series": series}


def get_strike_oi_changes(symbol: str) -> dict:
    with engine.connect() as con:
        latest_date = con.execute(
            text(f"SELECT MAX(date) FROM india.fo_oi WHERE symbol=:symbol "
                 f"AND instrument IN {_OPTIONS_INSTRUMENTS_SQL}"),
            {"symbol": symbol}).scalar()
        if latest_date is None:
            return {"available": False}

        latest_data = pd.read_sql(
            text(f"SELECT expiry, strike, option_type, oi, chg_oi FROM india.fo_oi "
                 f"WHERE symbol=:symbol AND date=:latest_date "
                 f"AND instrument IN {_OPTIONS_INSTRUMENTS_SQL} AND oi IS NOT NULL AND oi > 0"),
            con, params={"symbol": symbol, "latest_date": latest_date})

    if len(latest_data) == 0:
        return {"available": False}

    nearest_exp = latest_data["expiry"].min()
    latest_data = latest_data[latest_data["expiry"] == nearest_exp].copy()
    latest_data["option_type"] = latest_data["option_type"].str.upper()

    ce = latest_data[latest_data["option_type"].isin(["CE", "C"])][["strike", "oi", "chg_oi"]].copy()
    pe = latest_data[latest_data["option_type"].isin(["PE", "P"])][["strike", "oi", "chg_oi"]].copy()
    ce.columns = ["strike", "ce_oi", "ce_chg_oi"]
    pe.columns = ["strike", "pe_oi", "pe_chg_oi"]
    merged = pd.merge(ce, pe, on="strike", how="outer").fillna(0).sort_values("strike")

    if len(merged) == 0:
        return {"available": False}

    strikes = [
        {
            "strike": float(r["strike"]), "ce_oi": int(r["ce_oi"]), "ce_chg_oi": int(r["ce_chg_oi"]),
            "pe_oi": int(r["pe_oi"]), "pe_chg_oi": int(r["pe_chg_oi"]),
        }
        for _, r in merged.iterrows()
    ]
    top_ce = merged.nlargest(5, "ce_chg_oi")
    top_pe = merged.nlargest(5, "pe_chg_oi")

    return {
        "available": True, "expiry": _fmt_date(nearest_exp), "strikes": strikes,
        "top_ce_additions": [
            {"strike": float(r["strike"]), "chg_oi": int(r["ce_chg_oi"]), "oi": int(r["ce_oi"])}
            for _, r in top_ce.iterrows()
        ],
        "top_pe_additions": [
            {"strike": float(r["strike"]), "chg_oi": int(r["pe_chg_oi"]), "oi": int(r["pe_oi"])}
            for _, r in top_pe.iterrows()
        ],
    }
