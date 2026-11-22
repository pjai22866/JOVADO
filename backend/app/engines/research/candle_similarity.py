"""Candle snapshot + historical similarity search — genuinely new
capability (confirmed nothing like it exists anywhere in the codebase).
Feature vectors, distance metric, variable-length window detection, and
the lookahead-safe proximity-to-S/R walk-forward logic all match the
design confirmed across investigation/design rounds — see that
conversation history for the reasoning, this is the implementation.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.engines.research.stock_profile import fmt_date, resample_ohlcv
from app.domains.delivery_windows import rolling_delivery_baseline, weighted_frame_average

# Reuses the Delivery Shock "Above avg" tier (1.3x) for both the single-
# day qualification and the elevated-run detection — not a new threshold.
_ELEVATED_MULTIPLIER = 1.3
_SHOCK_MULTIPLIER = 1.8  # "Shock spike" tier
# Percentiles catch high-participation regimes without imposing one absolute
# delivery percentage across stocks with structurally different baselines.
_HIGH_DELIVERY_PERCENTILE = 0.90
_RUN_DELIVERY_PERCENTILE = 0.80
_MIN_WINDOW_DAYS = 3
_MAX_WINDOW_DAYS = 20
_EXCLUSION_BUFFER_DAYS = 10
_MIN_FORWARD_DAYS = 20
_LOOKBACK_DAYS = 60  # how far back to look for qualifying events
_PATH_POINTS = 5
# Similarity search cost is per-qualifying-day; a stock in a persistently
# high-delivery regime can rack up far more qualifying days under the
# percentile rule than the shock rule alone produced. Cap to the most
# extreme N so a single request stays bounded.
_MAX_SINGLE_DAY_RESULTS = 8
# Same reasoning for multi-day runs — the percentile tier also feeds
# _detect_elevated_runs, so an ordinary large-cap stock (which routinely
# trades 40-60% delivery) can produce several qualifying runs where it
# previously produced none. Each _find_similar_window() call is
# inherently pricier than a single-day search (per-length candidate
# bands), so the cap here is tighter.
_MAX_WINDOW_RESULTS = 5


# ---------------------------------------------------------------------------
# Proximity to Support/Resistance — walk-forward, lookahead-safe (verified
# during design: only difference from a naive re-use of roll_levels() is
# that this applies the same rule to every historical row instead of a
# single latest-bar snapshot).
# ---------------------------------------------------------------------------

def _proximity_to_sr_series(df: pd.DataFrame) -> pd.Series:
    close = df["close"]

    roll_hi20 = df["high"].rolling(20).max()
    roll_lo20 = df["low"].rolling(20).min()
    daily_res = roll_hi20.where(roll_hi20 > close)
    daily_sup = roll_lo20.where(roll_lo20 < close)
    daily_dist_res = ((daily_res - close) / close * 100).fillna(0)
    daily_dist_sup = ((close - daily_sup) / close * 100).fillna(0)
    daily_min_dist = pd.concat([daily_dist_res, daily_dist_sup], axis=1).min(axis=1)

    wk = resample_ohlcv(df, "W-FRI")
    wk_roll_hi12 = wk["high"].rolling(12).max().shift(1)
    wk_roll_lo12 = wk["low"].rolling(12).min().shift(1)
    wk_lookup = pd.DataFrame({
        "DATE": pd.to_datetime(wk["DATE"]), "hi12": wk_roll_hi12, "lo12": wk_roll_lo12,
    }).sort_values("DATE")

    daily_dates = pd.to_datetime(df["DATE"])
    merged = pd.merge_asof(pd.DataFrame({"DATE": daily_dates}).sort_values("DATE"), wk_lookup, on="DATE")
    weekly_res = merged["hi12"].where(merged["hi12"] > close.values)
    weekly_sup = merged["lo12"].where(merged["lo12"] < close.values)
    weekly_dist_res = ((weekly_res - close.values) / close.values * 100).fillna(0)
    weekly_dist_sup = ((close.values - weekly_sup) / close.values * 100).fillna(0)
    weekly_min_dist = pd.concat([weekly_dist_res, weekly_dist_sup], axis=1).min(axis=1)

    return pd.concat(
        [daily_min_dist.reset_index(drop=True), weekly_min_dist.reset_index(drop=True)], axis=1
    ).min(axis=1)


# ---------------------------------------------------------------------------
# Single-day features
# ---------------------------------------------------------------------------

def _single_day_features(
    df: pd.DataFrame,
    proximity: pd.Series,
    shock_ratio: pd.Series,
    delivery_percentile: pd.Series,
    volume_ratio: pd.Series,
) -> pd.DataFrame:
    o, h, low, c = df["open"], df["high"], df["low"], df["close"]
    rng = (h - low).replace(0, np.nan)
    signed_body_pct = (c - o) / rng * 100
    upper_wick_pct = (h - np.maximum(o, c)) / rng * 100
    lower_wick_pct = (np.minimum(o, c) - low) / rng * 100
    avg_range_20 = (h - low).rolling(20).mean()
    relative_range = (h - low) / avg_range_20.replace(0, np.nan)

    return pd.DataFrame({
        "signed_body_pct": signed_body_pct,
        "upper_wick_pct": upper_wick_pct,
        "lower_wick_pct": lower_wick_pct,
        "relative_range": relative_range,
        "proximity_to_sr": proximity.values,
        "delivery_ratio": shock_ratio.values,
        "delivery_percentile": delivery_percentile.values,
        "volume_ratio": volume_ratio.values,
    })


def _delivery_shock_series(df: pd.DataFrame) -> pd.Series:
    """Same weighted prior-20D baseline as the current Delivery tab."""
    baseline = rolling_delivery_baseline(df, 20, exclude_latest=True)
    return pd.to_numeric(df["deliv_pct"], errors="coerce") / baseline.replace(0,np.nan)


def _delivery_percentile_series(df: pd.DataFrame) -> pd.Series:
    """Walk-forward percentile of today's delivery within its own 60 bars."""
    def percentile(values: np.ndarray) -> float:
        valid = values[~np.isnan(values)]
        if len(valid) == 0:
            return np.nan
        return float(np.sum(valid <= valid[-1]) / len(valid))

    values = df["deliv_pct"].where(rolling_delivery_baseline(df, 20).notna())
    return values.rolling(60, min_periods=20).apply(percentile, raw=True).where(values.notna())


def _volume_ratio_series(df: pd.DataFrame) -> pd.Series:
    """Today's volume against the prior 20 sessions, excluding today."""
    baseline = df["volume"].shift(1).rolling(20, min_periods=10).mean()
    return df["volume"] / baseline.replace(0, np.nan)


# ---------------------------------------------------------------------------
# Variable-length window detection: contiguous runs where delivery% stays
# elevated (>= trailing 20d avg x 1.3) vs. a fixed 5-day rise.
# ---------------------------------------------------------------------------

def _detect_elevated_runs(
    df: pd.DataFrame,
    shock_ratio: pd.Series,
    delivery_percentile: pd.Series,
) -> list[tuple[int, int]]:
    lookback_start = max(0, len(df) - _LOOKBACK_DAYS)
    elevated = (
        (shock_ratio >= _ELEVATED_MULTIPLIER)
        | (delivery_percentile >= _RUN_DELIVERY_PERCENTILE)
    ).fillna(False)

    runs = []
    run_start = None
    for i in range(lookback_start, len(df)):
        if elevated.iloc[i]:
            if run_start is None:
                run_start = i
        else:
            if run_start is not None:
                length = i - run_start
                if _MIN_WINDOW_DAYS <= length <= _MAX_WINDOW_DAYS:
                    runs.append((run_start, i - 1))
                run_start = None
    if run_start is not None:
        length = len(df) - run_start
        if _MIN_WINDOW_DAYS <= length <= _MAX_WINDOW_DAYS:
            runs.append((run_start, len(df) - 1))
    return runs


def _resample_path(closes: np.ndarray, k: int = _PATH_POINTS) -> np.ndarray:
    """Normalize a close-price path to [0,1] then resample to k points by
    proportional position — length-invariant shape representation,
    verified during design (steady rises of different lengths resample
    to near-identical vectors; genuinely different shapes stay distinct)."""
    n = len(closes)
    lo, hi = closes.min(), closes.max()
    norm = (closes - lo) / (hi - lo) if hi > lo else np.zeros(n)
    src_x = np.linspace(0, 1, n)
    dst_x = np.linspace(0, 1, k)
    return np.interp(dst_x, src_x, norm)


def _window_features_by_length(
    df: pd.DataFrame,
    length: int,
    proximity: pd.Series,
    shock_ratio: pd.Series,
    delivery_percentile: pd.Series,
    volume_ratio: pd.Series,
) -> dict[str, np.ndarray]:
    """Vectorized: the non-path features for a window of this exact
    length, ending at every possible index at once. Each array is
    indexed by end_idx (window = [end_idx-length+1, end_idx]). This is
    what made the search slow initially — computing this per-candidate
    with pandas .iloc slicing (thousands of small DataFrame ops) instead
    of once per length with rolling windows over the whole series."""
    o = df["open"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    c = df["close"].to_numpy(dtype=float)

    rng = h - low
    rng_safe = np.where(rng == 0, np.nan, rng)
    body_pct = pd.Series(np.abs(c - o) / rng_safe * 100)
    upper_pct = pd.Series((h - np.maximum(o, c)) / rng_safe * 100)
    lower_pct = pd.Series((np.minimum(o, c) - low) / rng_safe * 100)

    avg_body = body_pct.rolling(length).mean().to_numpy()
    avg_upper = upper_pct.rolling(length).mean().to_numpy()
    avg_lower = lower_pct.rolling(length).mean().to_numpy()

    window_high = pd.Series(h).rolling(length).max()
    window_low = pd.Series(low).rolling(length).min()
    window_range = (window_high - window_low)
    # Rolling-mean-of-rolling-range over a trailing 90-row lookback is
    # exactly equivalent to the original per-candidate definition ("mean
    # of this-length ranges within the trailing 90 rows ending here") —
    # min_periods=length (not the full 90) so it activates as soon as
    # there's at least one full extra window to compare against, same
    # adaptive spirit as the original's .dropna()-then-mean.
    baseline = window_range.rolling(90, min_periods=length).mean().to_numpy()
    window_range_np = window_range.to_numpy()
    # baseline has NaN at warmup positions (min_periods not yet met) —
    # NaN/comparison always evaluates False so those correctly fall
    # through to np.nan, but numpy still warns on the NaN-involving
    # division itself; expected and handled, silenced explicitly.
    with np.errstate(invalid="ignore", divide="ignore"):
        relative_range = np.where(baseline > 0, window_range_np / baseline, np.nan)

    return {
        "window_length_days": np.full(len(df), float(length)),
        "avg_body_pct": avg_body,
        "avg_upper_wick_pct": avg_upper,
        "avg_lower_wick_pct": avg_lower,
        "relative_range": relative_range,
        "proximity_to_sr": proximity.to_numpy(),
        "avg_delivery_ratio": shock_ratio.rolling(length).mean().to_numpy(),
        "avg_delivery_percentile": delivery_percentile.rolling(length).mean().to_numpy(),
        "avg_volume_ratio": volume_ratio.rolling(length).mean().to_numpy(),
    }


def _window_features(
    df: pd.DataFrame,
    start_idx: int,
    end_idx: int,
    proximity: pd.Series,
    shock_ratio: pd.Series,
    delivery_percentile: pd.Series,
    volume_ratio: pd.Series,
) -> dict | None:
    """Single-window version (used only for the target window, called
    once — the O(n) cost that mattered was the CANDIDATE side, now
    vectorized via _window_features_by_length)."""
    length = end_idx - start_idx + 1
    window = df.iloc[start_idx:end_idx + 1]
    if window["high"].max() <= window["low"].min():
        return None

    by_length = _window_features_by_length(
        df,
        length,
        proximity,
        shock_ratio,
        delivery_percentile,
        volume_ratio,
    )
    closes = window["close"].to_numpy(dtype=float)
    path = _resample_path(closes)

    feats = {k: float(v[end_idx]) for k, v in by_length.items()}
    for i, p in enumerate(path):
        feats[f"path_{i}"] = float(p)
    return feats


# ---------------------------------------------------------------------------
# Similarity search
# ---------------------------------------------------------------------------

def _zscore_distance(target: dict, candidates: list[dict]) -> list[float]:
    keys = list(target.keys())
    matrix = np.array([[c[k] for k in keys] for c in candidates] + [[target[k] for k in keys]], dtype=float)
    mu = np.nanmean(matrix, axis=0)
    sigma = np.nanstd(matrix, axis=0)
    sigma = np.where(sigma == 0, 1, sigma)
    z = (matrix - mu) / sigma
    z = np.nan_to_num(z, nan=0.0)
    target_z = z[-1]
    cand_z = z[:-1]
    return list(np.linalg.norm(cand_z - target_z, axis=1))


def _find_similar_single_day(df: pd.DataFrame, target_idx: int, features: pd.DataFrame) -> tuple[int, float] | None:
    n = len(df)
    eligible = []
    for i in range(20, n - _MIN_FORWARD_DAYS):  # need 20d warmup for relative_range/proximity, 20d forward data
        if abs(i - target_idx) <= _EXCLUSION_BUFFER_DAYS:
            continue
        row = features.iloc[i]
        if row.isna().any():
            continue
        eligible.append(i)
    if not eligible:
        return None

    target_feats = features.iloc[target_idx].to_dict()
    if pd.isna(list(target_feats.values())).any():
        return None
    cand_feats = [features.iloc[i].to_dict() for i in eligible]
    distances = _zscore_distance(target_feats, cand_feats)
    best = int(np.argmin(distances))
    return eligible[best], float(distances[best])


def _find_similar_window(
    df: pd.DataFrame,
    start_idx: int,
    end_idx: int,
    proximity: pd.Series,
    shock_ratio: pd.Series,
    delivery_percentile: pd.Series,
    volume_ratio: pd.Series,
) -> tuple[int, int, float] | None:
    length = end_idx - start_idx + 1
    target_feats = _window_features(
        df,
        start_idx,
        end_idx,
        proximity,
        shock_ratio,
        delivery_percentile,
        volume_ratio,
    )
    if target_feats is None or any(pd.isna(v) for v in target_feats.values()):
        return None

    n = len(df)
    close_np = df["close"].to_numpy(dtype=float)
    length_band = range(max(_MIN_WINDOW_DAYS, length - 2), min(_MAX_WINDOW_DAYS, length + 2) + 1)

    candidates = []
    candidate_ranges = []
    for cand_len in length_band:
        by_length = _window_features_by_length(
            df,
            cand_len,
            proximity,
            shock_ratio,
            delivery_percentile,
            volume_ratio,
        )
        # Vectorized eligibility mask over every possible end_idx for this
        # length: enough warmup, enough forward data left, and outside the
        # exclusion buffer around the target window — computed once as a
        # boolean array instead of a per-candidate early-continue.
        end_indices = np.arange(n)
        cand_starts = end_indices - cand_len + 1
        warmup_ok = end_indices >= (cand_len - 1 + 20)
        forward_ok = end_indices <= (n - 1 - _MIN_FORWARD_DAYS)
        outside_buffer = (end_indices < start_idx - _EXCLUSION_BUFFER_DAYS) | (cand_starts > end_idx + _EXCLUSION_BUFFER_DAYS)
        no_nan = ~(
            np.isnan(by_length["avg_body_pct"]) | np.isnan(by_length["avg_upper_wick_pct"])
            | np.isnan(by_length["avg_lower_wick_pct"]) | np.isnan(by_length["relative_range"])
            | np.isnan(by_length["proximity_to_sr"])
            | np.isnan(by_length["avg_delivery_ratio"])
            | np.isnan(by_length["avg_delivery_percentile"])
            | np.isnan(by_length["avg_volume_ratio"])
        )
        eligible_mask = warmup_ok & forward_ok & outside_buffer & no_nan
        eligible_idx = end_indices[eligible_mask]

        for e in eligible_idx:
            s = e - cand_len + 1
            path = _resample_path(close_np[s:e + 1])
            feats = {k: float(v[e]) for k, v in by_length.items()}
            for i, p in enumerate(path):
                feats[f"path_{i}"] = float(p)
            candidates.append(feats)
            candidate_ranges.append((int(s), int(e)))

    if not candidates:
        return None

    distances = _zscore_distance(target_feats, candidates)
    best = int(np.argmin(distances))
    best_start, best_end = candidate_ranges[best]
    return best_start, best_end, float(distances[best])


# ---------------------------------------------------------------------------
# Forward outcome
# ---------------------------------------------------------------------------

def _forward_outcome(df: pd.DataFrame, anchor_idx: int, anchor_high: float) -> dict:
    close = df["close"]
    base = float(close.iloc[anchor_idx])
    n = len(df)

    def _ret(days: int) -> float | None:
        idx = anchor_idx + days
        if idx >= n:
            return None
        return round((float(close.iloc[idx]) - base) / base * 100, 2)

    horizon_end = min(anchor_idx + 10, n - 1)
    fwd_window = close.iloc[anchor_idx + 1:horizon_end + 1]
    max_gain_10d = round((float(fwd_window.max()) - base) / base * 100, 2) if len(fwd_window) else None
    max_drawdown_10d = round((float(fwd_window.min()) - base) / base * 100, 2) if len(fwd_window) else None
    breakout_10d = bool(len(fwd_window) and fwd_window.max() > anchor_high)

    return {
        "return_5d": _ret(5),
        "return_10d": _ret(10),
        "return_20d": _ret(20),
        "max_gain_10d": max_gain_10d,
        "max_drawdown_10d": max_drawdown_10d,
        "breakout_10d": breakout_10d,
    }


def _ohlc_bar(df: pd.DataFrame, idx: int) -> dict:
    row = df.iloc[idx]
    return {
        "date": fmt_date(row["DATE"]),
        "open": round(float(row["open"]), 2), "high": round(float(row["high"]), 2),
        "low": round(float(row["low"]), 2), "close": round(float(row["close"]), 2),
    }


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def get_candle_snapshots(symbol: str, df: pd.DataFrame) -> dict:
    n = len(df)
    if n < 40:
        return {"symbol": symbol, "single_day": [], "multi_day_window": []}

    proximity = _proximity_to_sr_series(df)
    shock_ratio = _delivery_shock_series(df)
    delivery_percentile = _delivery_percentile_series(df)
    volume_ratio = _volume_ratio_series(df)
    single_day_feats = _single_day_features(
        df,
        proximity,
        shock_ratio,
        delivery_percentile,
        volume_ratio,
    )

    lookback_start = max(20, n - _LOOKBACK_DAYS)

    # Qualify on either a relative shock or top-decile delivery with at
    # least normal volume, then rank by whichever margin is most extreme
    # of its own threshold, so the two scales are comparable) and keep
    # only the top _MAX_SINGLE_DAY_RESULTS — the similarity search itself
    # is only run for the days that survive the cap, not every candidate.
    qualifying = []
    for i in range(lookback_start, n):
        shock = shock_ratio.iloc[i]
        percentile = delivery_percentile.iloc[i]
        vol_ratio = volume_ratio.iloc[i]
        shock_ok = pd.notna(shock) and shock >= _SHOCK_MULTIPLIER
        percentile_ok = (
            pd.notna(percentile)
            and percentile >= _HIGH_DELIVERY_PERCENTILE
            and pd.notna(vol_ratio)
            and vol_ratio >= 1.0
        )
        if not (shock_ok or percentile_ok):
            continue
        shock_score = float(shock) / _SHOCK_MULTIPLIER if pd.notna(shock) else 0.0
        percentile_score = float(percentile) / _HIGH_DELIVERY_PERCENTILE if pd.notna(percentile) else 0.0
        qualifying.append((i, max(shock_score, percentile_score)))

    qualifying.sort(key=lambda pair: pair[1], reverse=True)
    top_indices = sorted(i for i, _ in qualifying[:_MAX_SINGLE_DAY_RESULTS])

    single_day_results = []
    for i in top_indices:
        match = _find_similar_single_day(df, i, single_day_feats)
        if match is None:
            continue
        match_idx, distance = match
        row = df.iloc[i]
        shock = shock_ratio.iloc[i]
        single_day_results.append({
            "target": {
                **_ohlc_bar(df, i),
                "delivery_pct": round(float(row["deliv_pct"]), 2) if pd.notna(row["deliv_pct"]) else None,
                "shock_ratio": round(float(shock), 2) if pd.notna(shock) else None,
                "delivery_percentile": round(float(delivery_percentile.iloc[i]) * 100, 1)
                if pd.notna(delivery_percentile.iloc[i]) else None,
                "volume_ratio": round(float(volume_ratio.iloc[i]), 2)
                if pd.notna(volume_ratio.iloc[i]) else None,
            },
            "match": _ohlc_bar(df, match_idx),
            "outcome": _forward_outcome(df, match_idx, float(df["high"].iloc[match_idx])),
            "distance": round(distance, 3),
        })

    runs = _detect_elevated_runs(
        df.iloc[:n],
        shock_ratio.rename("shock"),
        delivery_percentile.rename("delivery_percentile"),
    )
    # only keep runs that end within the lookback window
    runs = [r for r in runs if r[1] >= lookback_start]

    # Rank runs by the same extremity score as single days (their peak
    # margin over either threshold, whichever tripped) and keep only the
    # most extreme _MAX_WINDOW_RESULTS before running the expensive
    # similarity search.
    def _run_score(start_idx: int, end_idx: int) -> float:
        shock_slice = shock_ratio.iloc[start_idx:end_idx + 1]
        percentile_slice = delivery_percentile.iloc[start_idx:end_idx + 1]
        shock_peak = float(shock_slice.max()) if shock_slice.notna().any() else 0.0
        percentile_peak = float(percentile_slice.max()) if percentile_slice.notna().any() else 0.0
        return max(shock_peak / _ELEVATED_MULTIPLIER, percentile_peak / _RUN_DELIVERY_PERCENTILE)

    scored_runs = sorted(runs, key=lambda r: _run_score(*r), reverse=True)
    top_runs = sorted(scored_runs[:_MAX_WINDOW_RESULTS])

    window_results = []
    for start_idx, end_idx in top_runs:
        match = _find_similar_window(
            df,
            start_idx,
            end_idx,
            proximity,
            shock_ratio,
            delivery_percentile,
            volume_ratio,
        )
        if match is None:
            continue
        match_start, match_end, distance = match
        target_bars = [_ohlc_bar(df, i) for i in range(start_idx, end_idx + 1)]
        match_bars = [_ohlc_bar(df, i) for i in range(match_start, match_end + 1)]
        ddf = df["deliv_pct"].iloc[start_idx:end_idx + 1]
        window_results.append({
            "target": {"bars": target_bars, "avg_deliv_pct": weighted_frame_average(df.iloc[start_idx:end_idx + 1])},
            "match": {"bars": match_bars, "end_date": fmt_date(df.iloc[match_end]["DATE"])},
            "outcome": _forward_outcome(df, match_end, float(df["high"].iloc[match_start:match_end + 1].max())),
            "distance": round(distance, 3),
        })

    return {"symbol": symbol, "single_day": single_day_results, "multi_day_window": window_results}
