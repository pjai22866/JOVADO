"""Pattern-forming alert detection — the daily batch counterpart to the
per-stock candle-similarity search (candle_similarity.py). Runs across
the whole universe rather than one stock: finds symbols whose most
recent trading day newly qualifies as an unusual delivery event, then
runs the existing single-day similarity search for each.

Qualifying rule (D0-era decision): a fixed 45% delivery% / 1.8x shock
ratio threshold was tried first, then verified against live data — it
had quietly become true for 74% of the market during a sustained
market-wide elevated-delivery regime (avg. delivery% held at 54-57%
across 15 straight trading days), because an absolute number doesn't
adapt when the whole distribution shifts. Replaced with a cross-
sectional percentile cut, recomputed fresh from each day's own
distribution — top `QUALIFY_PERCENTILE`% of the (liquidity-filtered)
universe by EITHER shock_ratio or raw delivery%, mirroring the OR
semantics of the original per-stock rule. Verified against live data at
authoring time: top 2% -> 118 qualifying stocks (vs. 2,369 under the
old fixed rule) for the same trading day.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.pattern_alert import PatternAlert
from app.engines.data.universe import get_etf_excluded_symbols
from app.engines.research.candle_similarity import (
    _delivery_percentile_series,
    _delivery_shock_series,
    _find_similar_single_day,
    _forward_outcome,
    _ohlc_bar,
    _proximity_to_sr_series,
    _single_day_features,
    _volume_ratio_series,
)
from app.engines.research.stock_profile import load_price_history
from app.engines.smart_engine.cache import _json_safe
from app.domains.delivery_windows import dated_delivery_frame, rolling_delivery_baseline, percentage_signal_allowed

logger = logging.getLogger(__name__)

PATTERN_ALERT_ENGINE_VERSION = "2.0.0-weighted-delivery-t2t"

MIN_HISTORY_DAYS = 21
# Same 20-day trailing window already used throughout this codebase for
# volume-based checks (dry_up_detection(), delivery_shock() in
# delivery_volume.py) — reused here for consistency, not a new window
# length. Verified against live data: ~25,000 excludes roughly the
# bottom 20% of the eligible universe by 20d avg volume (611/3093),
# which is the tail where a 99th-percentile delivery reading turns out
# to mean "almost nobody trades this" rather than "genuinely unusual."
MIN_AVG_VOLUME_20D = 25_000

QUALIFY_PERCENTILE = 2.0  # top 2%, cross-sectional, either leg (OR)
STRONG_RETURN_20D_THRESHOLD = 8.0  # tier-2 "strong match" bar
MIN_BARS_FOR_SEARCH = 40  # matches candle_similarity.get_candle_snapshots()'s own floor


def _load_universe_snapshot() -> pd.DataFrame:
    """One bulk query for the whole universe's symbol/date/deliv_pct/
    volume — far cheaper than one query per symbol for the
    cross-sectional ranking step (this alone is ~2s for ~3,300 rows x
    3,195 symbols, vs. minutes if done per-symbol)."""
    with engine.connect() as con:
        return pd.read_sql(text("SELECT symbol, date, deliv_pct, deliv_qty, volume, series FROM india.prices WHERE date >= (SELECT MAX(date) FROM india.prices) - 100 ORDER BY symbol, date"), con)


def compute_qualifying_symbols(percentile: float = QUALIFY_PERCENTILE) -> pd.DataFrame:
    """Cross-sectional: which symbols are in the top `percentile`% of
    TODAY's shock_ratio or raw delivery%, among liquid, sufficiently-
    historied symbols. Recomputed fresh every call from that day's own
    distribution — see module docstring for why that matters.

    Returns a DataFrame with columns: symbol, date, deliv_pct,
    shock_ratio, trigger_type ("shock_ratio" | "abs_delivery" | "both").
    """
    raw = _load_universe_snapshot()
    latest_trading_date = raw["date"].max()

    # ETFs' delivery% reflects authorized-participant creation/redemption
    # arbitrage, not retail-vs-institutional accumulation — the same
    # signal this whole job is built on doesn't mean the same thing for
    # them. See app.engines.data.universe for the filter design.
    excluded = get_etf_excluded_symbols()
    raw = raw[~raw["symbol"].isin(excluded)]

    rows = []
    for sym, g in raw.groupby("symbol", sort=False):
        g = dated_delivery_frame(g)
        if len(g) < MIN_HISTORY_DAYS:
            continue
        # A symbol whose latest row isn't from the universe's most recent
        # trading day is stale (delisted, suspended, feed gap) — its
        # "latest" delivery% is old news, not something that newly
        # qualified today.
        if pd.Timestamp(g.iloc[-1]["DATE"]).date() != pd.Timestamp(latest_trading_date).date():
            continue
        avg20_vol = g["volume"].tail(20).mean()
        if avg20_vol < MIN_AVG_VOLUME_20D:
            continue
        today = g.iloc[-1]
        if not percentage_signal_allowed(g):
            continue
        avg20_deliv = rolling_delivery_baseline(g).iloc[-1]
        if pd.isna(avg20_deliv) or avg20_deliv <= 0 or pd.isna(today["deliv_pct"]):
            continue
        shock_ratio = float(today["deliv_pct"]) / avg20_deliv
        rows.append(
            {
                "symbol": sym,
                "date": pd.Timestamp(today["DATE"]).date(),
                "deliv_pct": float(today["deliv_pct"]),
                "shock_ratio": shock_ratio,
            }
        )

    eligible = pd.DataFrame(rows)
    if eligible.empty:
        return eligible

    shock_cut = eligible["shock_ratio"].quantile(1 - percentile / 100)
    deliv_cut = eligible["deliv_pct"].quantile(1 - percentile / 100)

    shock_hit = eligible["shock_ratio"] >= shock_cut
    deliv_hit = eligible["deliv_pct"] >= deliv_cut
    mask = shock_hit | deliv_hit
    qualifying = eligible[mask].copy()
    q_shock_hit = shock_hit[mask].to_numpy()
    q_deliv_hit = deliv_hit[mask].to_numpy()
    qualifying["trigger_type"] = np.select(
        [q_shock_hit & q_deliv_hit, q_shock_hit],
        ["both", "shock_ratio"],
        default="abs_delivery",
    )
    return qualifying.reset_index(drop=True)


def detect_pattern_alert_for_symbol(symbol: str, df: pd.DataFrame, trigger_row: pd.Series) -> dict | None:
    """Runs the existing single-day similarity search on `symbol`'s most
    recent trading day (already confirmed newly-qualifying by
    compute_qualifying_symbols) and returns the alert record, or None if
    there isn't enough history or no valid historical analog exists."""
    n = len(df)
    if n < MIN_BARS_FOR_SEARCH:
        return None

    proximity = _proximity_to_sr_series(df)
    # Keep the one-day Pattern Alert search on the same feature set as the
    # Candle Similarity engine.  The latter added delivery/volume context;
    # passing those series here prevents a refresh from failing once per
    # qualifying symbol and makes each comparison genuinely like-for-like.
    shock_ratio = _delivery_shock_series(df)
    delivery_percentile = _delivery_percentile_series(df)
    volume_ratio = _volume_ratio_series(df)
    feats = _single_day_features(
        df,
        proximity,
        shock_ratio,
        delivery_percentile,
        volume_ratio,
    )
    match = _find_similar_single_day(df, n - 1, feats)
    if match is None:
        return None

    match_idx, distance = match
    outcome = _forward_outcome(df, match_idx, float(df["high"].iloc[match_idx]))
    is_strong = bool(outcome["breakout_10d"]) and outcome["return_20d"] is not None and outcome["return_20d"] >= STRONG_RETURN_20D_THRESHOLD

    as_of = df.iloc[n - 1]["DATE"]
    match_date = df.iloc[match_idx]["DATE"]

    # Above-SMA filters (approved 2026-08-27): df is already loaded here
    # for the similarity search, so this is free -- no extra query. Raw
    # values stored, not a precomputed above_sma_50/200 boolean -- see
    # the PatternAlert model's own comment for why. Same rolling-mean
    # idiom stock_profile.py/all_index.py already use for SMA50 (SMA200
    # is new -- confirmed nothing computed it anywhere in this codebase
    # before now).
    close = float(df["close"].iloc[-1])
    sma_50 = float(df["close"].rolling(50).mean().iloc[-1]) if n >= 50 else None
    sma_200 = float(df["close"].rolling(200).mean().iloc[-1]) if n >= 200 else None

    return {
        "symbol": symbol,
        "as_of_date": as_of.date() if hasattr(as_of, "date") else as_of,
        "trigger_type": trigger_row["trigger_type"],
        "shock_ratio": round(float(trigger_row["shock_ratio"]), 2),
        "delivery_pct": round(float(trigger_row["deliv_pct"]), 2),
        "match_date": match_date.date() if hasattr(match_date, "date") else match_date,
        "distance": round(float(distance), 3),
        "return_5d": outcome["return_5d"],
        "return_10d": outcome["return_10d"],
        "return_20d": outcome["return_20d"],
        "max_drawdown_10d": outcome["max_drawdown_10d"],
        "breakout_10d": bool(outcome["breakout_10d"]),
        "close": round(close, 2),
        "sma_50": round(sma_50, 2) if sma_50 is not None else None,
        "sma_200": round(sma_200, 2) if sma_200 is not None else None,
        "tier": 2 if is_strong else 1,
        "full_result": {
            "target": _ohlc_bar(df, n - 1),
            "match": _ohlc_bar(df, match_idx),
            "outcome": outcome,
        },
    }


def upsert_pattern_alert(alert: dict) -> None:
    """Write one alert row. Upserts on (symbol, as_of_date) so a same-day
    rerun overwrites rather than duplicating — same convention as
    upsert_verdict()."""
    stmt = pg_insert(PatternAlert).values(
        symbol=alert["symbol"],
        as_of_date=alert["as_of_date"],
        computed_at=datetime.now(timezone.utc),
        engine_version=PATTERN_ALERT_ENGINE_VERSION,
        trigger_type=alert["trigger_type"],
        shock_ratio=alert["shock_ratio"],
        delivery_pct=alert["delivery_pct"],
        match_date=alert["match_date"],
        distance=alert["distance"],
        return_5d=alert["return_5d"],
        return_10d=alert["return_10d"],
        return_20d=alert["return_20d"],
        max_drawdown_10d=alert["max_drawdown_10d"],
        breakout_10d=alert["breakout_10d"],
        close=alert["close"],
        sma_50=alert["sma_50"],
        sma_200=alert["sma_200"],
        tier=alert["tier"],
        full_result=_json_safe(alert["full_result"]),
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["symbol", "as_of_date"],
        set_={
            "computed_at": stmt.excluded.computed_at,
            "engine_version": stmt.excluded.engine_version,
            "trigger_type": stmt.excluded.trigger_type,
            "shock_ratio": stmt.excluded.shock_ratio,
            "delivery_pct": stmt.excluded.delivery_pct,
            "match_date": stmt.excluded.match_date,
            "distance": stmt.excluded.distance,
            "return_5d": stmt.excluded.return_5d,
            "return_10d": stmt.excluded.return_10d,
            "return_20d": stmt.excluded.return_20d,
            "max_drawdown_10d": stmt.excluded.max_drawdown_10d,
            "breakout_10d": stmt.excluded.breakout_10d,
            "close": stmt.excluded.close,
            "sma_50": stmt.excluded.sma_50,
            "sma_200": stmt.excluded.sma_200,
            "tier": stmt.excluded.tier,
            "full_result": stmt.excluded.full_result,
        },
    )
    with engine.begin() as con:
        con.execute(stmt)


def run_pattern_alert_detection() -> dict:
    """Orchestrator: compute today's qualifying set, run the similarity
    search for each, upsert results. A failure on one symbol is caught
    and logged, not allowed to abort the batch — same resilience
    convention as recompute_all_verdicts()."""
    qualifying = compute_qualifying_symbols()
    ok, failed, skipped, tier2 = 0, 0, 0, 0
    t0 = time.time()

    for _, trigger_row in qualifying.iterrows():
        symbol = trigger_row["symbol"]
        try:
            df = load_price_history(symbol)
            alert = detect_pattern_alert_for_symbol(symbol, df, trigger_row)
            if alert is None:
                skipped += 1
                continue
            upsert_pattern_alert(alert)
            ok += 1
            if alert["tier"] == 2:
                tier2 += 1
        except Exception:
            logger.exception("pattern alert detection failed for %s", symbol)
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {
        "qualifying": len(qualifying),
        "ok": ok,
        "failed": failed,
        "skipped": skipped,
        "tier2_strong": tier2,
        "elapsed_sec": elapsed,
    }
    logger.info("pattern alert detection complete: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Read path — Scan tab's Pattern Alerts page
# ---------------------------------------------------------------------------

# Recurrence tracking (approved 2026-08-27) -- how many distinct days a
# symbol has appeared in india.pattern_alerts within a rolling window.
# Pure read-side aggregation over data that already persists (upsert is
# keyed on (symbol, as_of_date), never overwrites a different day's row
# -- confirmed no purge/retention job exists anywhere in this pipeline).
# No new table, no new job.
RECURRENCE_WINDOW_DAYS = 30
# Live-checked against the real distribution before picking this
# (2026-08-27, 395 symbols / 753 rows / 12 trading days of history so
# far): median recurrence = 1, 75th percentile = 2, max = 8. 5+ sits at
# roughly the top 8% of symbols -- more than double the 75th percentile,
# a genuinely selective minority rather than routine noise. Calibrated
# on a 12-day sample (the job is new, a full 30-day window hasn't
# accumulated yet) -- worth re-checking once ~30 calendar days of
# history exists.
RECURRENCE_NOTABLE_THRESHOLD = 5


def _get_recurrence_30d(as_of: date) -> dict[str, int]:
    """Distinct-day appearance count per symbol in the RECURRENCE_WINDOW_DAYS
    trailing `as_of` (not "today") -- so browsing to a past date via
    prev/next shows that date's own historically-accurate recurrence,
    not one computed from today's window."""
    cutoff = as_of - pd.Timedelta(days=RECURRENCE_WINDOW_DAYS)
    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, COUNT(DISTINCT as_of_date) AS recurrence
                FROM india.pattern_alerts
                WHERE as_of_date > :cutoff AND as_of_date <= :as_of
                GROUP BY symbol
                """
            ),
            {"cutoff": cutoff, "as_of": as_of},
        ).all()
    return {r.symbol: r.recurrence for r in rows}


def get_pattern_alerts_page(
    as_of_date: date | None = None,
    above_sma_50: bool = False,
    above_sma_200: bool = False,
) -> dict:
    """Available alert dates (for prev/next navigation) plus the
    selected day's alerts, split into tier1/tier2 and sorted by
    return_20d descending (the agreed default). Outcome fields are
    nested to match SnapshotOutcome's shape (candle_similarity.py's
    per-stock equivalent) so the frontend can reuse OutcomeLine as-is
    instead of a second renderer for the same data.

    above_sma_50/above_sma_200 (approved 2026-08-27): the comparison
    itself (close > sma_X) lives HERE, isolated to this one query, not
    baked into detection -- Jaimin may refine the definition later
    (different period, EMA instead of SMA, a % buffer) without needing
    a backfill, since the raw close/sma_50/sma_200 values are already
    stored. A symbol with a null sma_50/sma_200 (insufficient history)
    is honestly excluded when that filter is on, never guessed at."""
    with engine.connect() as con:
        dates = con.execute(text("SELECT DISTINCT as_of_date FROM india.pattern_alerts ORDER BY as_of_date")).scalars().all()

    if not dates:
        return {"as_of_date": None, "available_dates": [], "tier1": [], "tier2": []}

    selected = as_of_date if as_of_date in dates else dates[-1]

    where_extra = ""
    if above_sma_50:
        where_extra += " AND close > sma_50"
    if above_sma_200:
        where_extra += " AND close > sma_200"

    with engine.connect() as con:
        rows = con.execute(
            text(
                f"""
                SELECT symbol, trigger_type, shock_ratio, delivery_pct, match_date,
                       distance, return_5d, return_10d, return_20d, max_drawdown_10d,
                       breakout_10d, close, sma_50, sma_200, tier, engine_version
                FROM india.pattern_alerts
                WHERE as_of_date = :d {where_extra}
                ORDER BY return_20d DESC NULLS LAST
                """
            ),
            {"d": selected},
        ).mappings().all()

    recurrence = _get_recurrence_30d(selected)

    def _row_to_alert(r) -> dict:
        recurrence_30d = recurrence.get(r["symbol"], 1)
        return {
            "symbol": r["symbol"],
            "trigger_type": r["trigger_type"],
            "shock_ratio": r["shock_ratio"],
            "delivery_pct": r["delivery_pct"],
            "match_date": r["match_date"].isoformat(),
            "distance": r["distance"],
            "close": r["close"],
            "sma_50": r["sma_50"],
            "sma_200": r["sma_200"],
            "recurrence_30d": recurrence_30d,
            "notable_recurrence": recurrence_30d >= RECURRENCE_NOTABLE_THRESHOLD,
            "outcome": {
                "return_5d": r["return_5d"],
                "return_10d": r["return_10d"],
                "return_20d": r["return_20d"],
                "max_drawdown_10d": r["max_drawdown_10d"],
                "breakout_10d": r["breakout_10d"],
            },
        }

    current = [r for r in rows if r["engine_version"] == PATTERN_ALERT_ENGINE_VERSION]
    legacy = [r for r in rows if r["engine_version"] != PATTERN_ALERT_ENGINE_VERSION]
    tier1 = [_row_to_alert(r) for r in current if r["tier"] == 1]
    tier2 = [_row_to_alert(r) for r in current if r["tier"] == 2]

    return {
        "as_of_date": selected.isoformat(),
        "available_dates": [d.isoformat() for d in dates],
        "tier1": tier1,
        "tier2": tier2,
        "engine_version": PATTERN_ALERT_ENGINE_VERSION,
        "legacy_reference": [_row_to_alert(r) for r in legacy],
        "calculation_note": "Earlier-calculation records are retained separately for reference; current alerts use weighted delivery with T2T safeguards.",
    }
