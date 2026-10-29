"""Seasonality sub-tab detail engine: KPIs, seasonal verdict, current-month
progress, best/worst months, year-by-year breakdown, and Nifty-relative
alpha for one symbol's Stock Profile Seasonality tab. Ported from the
Streamlit project's tabs/stock_profile.py SEC 4, with three confirmed bugs
fixed rather than replicated:

  - Current Month Progress filtered daily prices by month number only (no
    year filter), pooling every year's same-month trading days together —
    reproduced live: RELIANCE's "August" rows spanned 2019-2026 (134 rows)
    instead of just August 2026 (9 rows), exactly the shape of bug that
    produces a "+1270% vs expected +17%" reading. Fixed by filtering on
    year AND month, and using a real weekday count (numpy.busday_count)
    for days_total instead of a hardcoded 22.
  - The seasonal Bias badge and the Seasonal Verdict banner used two
    different threshold sets in the original. Unified to one here.
  - Nifty Relative Seasonality alpha compared a stock's full 10-11-year
    average against Nifty's 4-5-year average — a like-for-like mismatch,
    since Nifty's covered years are always a strict subset of the stock's
    (confirmed via india.monthly_returns). Fixed to compare only over the
    years Nifty actually has data for, per month.
"""
from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pandas as pd
from sqlalchemy import text

from app.db.base import engine
from app.engines.research.legacy_verdict import get_legacy_verdict
from app.engines.research.seasonality import get_master_history_through
from app.engines.research.stock_profile import load_price_history

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

_BULLISH_AVG, _BULLISH_WR = 1.5, 60.0
_BEARISH_AVG, _BEARISH_WR = -1.5, 40.0
_EDGE_GENUINE, _EDGE_MARGINAL = 1.5, 0.5


def _seasonal_bias(avg_return: float, win_rate: float) -> str:
    """Single unified threshold — used by both the KPI Bias badge and the
    Seasonal Verdict banner. The original used two different threshold
    sets for these two spots; that inconsistency is deliberately not
    replicated here."""
    if avg_return >= _BULLISH_AVG and win_rate >= _BULLISH_WR:
        return "BULLISH"
    if avg_return <= _BEARISH_AVG and win_rate <= _BEARISH_WR:
        return "BEARISH"
    return "NEUTRAL"


def _weekly_trend_bucket(weekly: dict | None) -> str:
    """Same substring-collapse legacy_verdict.combine_verdicts() already
    uses — CAUTIOUSLY BULLISH/BEARISH count as their plain counterparts."""
    if not weekly:
        return "NEUTRAL"
    v = weekly["verdict"]
    if "BULLISH" in v:
        return "BULLISH"
    if "BEARISH" in v:
        return "BEARISH"
    return "NEUTRAL"


# (seasonal_bias, weekly_trend) -> (label, detail). Confirmed 3x3 design —
# two cells (BEARISH, BULLISH) and (BULLISH, NEUTRAL)/(NEUTRAL, *) didn't
# exist in the original's boolean-only alignment check; filled in here for
# completeness now that both sides are properly 3-way.
_VERDICT_MATRIX = {
    ("BULLISH", "BULLISH"): ("Aligned", "Both seasonality and weekly trend support the long side. Highest probability setup."),
    ("BULLISH", "NEUTRAL"): ("Weak season", "Seasonal tailwind present but the weekly trend isn't confirming direction yet."),
    ("BULLISH", "BEARISH"): ("Conflicting", "Seasonality favors longs but the weekly trend is against it. Wait for trend to align."),
    ("NEUTRAL", "BULLISH"): ("Weak season", "Weekly trend is strong but don't expect a seasonal tailwind this month."),
    ("NEUTRAL", "NEUTRAL"): ("Neutral", "No strong directional signal from either seasonality or weekly trend."),
    ("NEUTRAL", "BEARISH"): ("Avoid-leaning", "No seasonal tailwind and the weekly trend is bearish."),
    ("BEARISH", "BULLISH"): ("Conflicting", "Season is historically weak here but the weekly trend is bullish. Trend may override — watch closely."),
    ("BEARISH", "NEUTRAL"): ("Avoid-leaning", "Season is historically weak and the weekly trend isn't confirming strength."),
    ("BEARISH", "BEARISH"): ("Avoid", "Both seasonality and weekly trend are unfavorable. Not the time to buy."),
}


def _raw_monthly_returns(symbol: str) -> pd.DataFrame:
    with engine.connect() as con:
        return pd.read_sql(
            text(
                """
                SELECT year, month, ret_pct
                FROM india.monthly_returns
                WHERE symbol = :symbol
                  AND ret_pct IS NOT NULL
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                ORDER BY year, month
                """
            ),
            con, params={"symbol": symbol})


def _aggregate(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.dropna(subset=["ret_pct"])
    summary = raw.groupby("month").agg(
        avg_return=("ret_pct", "mean"),
        median_return=("ret_pct", "median"),
        win_rate=("ret_pct", lambda x: float((x > 0).sum()) / len(x) * 100),
        years=("ret_pct", "count"),
        worst_return=("ret_pct", "min"),
        best_return=("ret_pct", "max"),
    ).round(2).reset_index()
    summary["month_name"] = summary["month"].apply(lambda m: MONTH_NAMES[m - 1])
    return summary


def _confidence_score(cur_month_raw: pd.DataFrame, summary: pd.DataFrame, cur_month: int) -> tuple[int, str]:
    """0-100 composite: win rate (30%) + consistency/std (25%) + data
    depth (15%) + recent positive-year streak (15%) + 3-month-window
    alignment (15%). Needs >=3 years for the current month or scores 0."""
    if len(cur_month_raw) < 3:
        return 0, "Very Weak"

    win_rate = float((cur_month_raw["ret_pct"] > 0).sum()) / len(cur_month_raw) * 100
    score = min(30.0, win_rate * 0.375)

    std = cur_month_raw["ret_pct"].std()
    score += max(0.0, 25.0 - std * 2.5)

    years = len(cur_month_raw)
    score += min(15.0, years * 1.875)

    sorted_desc = cur_month_raw.sort_values("year", ascending=False)
    streak = 0
    for _, row in sorted_desc.iterrows():
        if row["ret_pct"] > 0:
            streak += 1
        else:
            break
    score += min(15.0, streak * 5.0)

    window_months = [((cur_month - 2) % 12) + 1, cur_month, (cur_month % 12) + 1]
    window = summary[summary["month"].isin(window_months)]
    if len(window) == 3 and (window["avg_return"] > 0).all():
        score += 15.0
    elif len(window) == 3 and (window["avg_return"] > 0).sum() >= 2:
        score += 8.0

    score = int(min(100, score))
    if score >= 75:
        label = "Strong"
    elif score >= 50:
        label = "Moderate"
    elif score >= 30:
        label = "Weak"
    else:
        label = "Very Weak"
    return score, label


def _month_progress(df: pd.DataFrame, expected_return: float | None) -> dict:
    today = date.today()
    d = df.copy()
    d["DATE"] = pd.to_datetime(d["DATE"])
    month_df = d[(d["DATE"].dt.year == today.year) & (d["DATE"].dt.month == today.month)]

    month_start = date(today.year, today.month, 1)
    next_month_start = date(today.year + (today.month == 12), (today.month % 12) + 1, 1)
    days_total = int(np.busday_count(month_start, next_month_start))
    days_elapsed = len(month_df)
    days_left = max(0, days_total - days_elapsed)
    progress_pct = min(100, round(days_elapsed / days_total * 100)) if days_total else 0

    if days_elapsed == 0:
        return {
            "days_elapsed": 0, "days_total": days_total, "days_left": days_left,
            "progress_pct": 0, "actual_return_pct": None,
            "expected_return_pct": expected_return, "ahead_of_pace": None,
        }

    month_open = float(month_df.iloc[0]["open"])
    month_last_close = float(month_df.iloc[-1]["close"])
    actual_return_pct = round((month_last_close - month_open) / month_open * 100, 2) if month_open else None
    ahead = (actual_return_pct is not None and expected_return is not None
             and actual_return_pct >= expected_return)

    return {
        "days_elapsed": days_elapsed, "days_total": days_total, "days_left": days_left,
        "progress_pct": progress_pct, "actual_return_pct": actual_return_pct,
        "expected_return_pct": expected_return, "ahead_of_pace": ahead,
    }


def _nifty_relative(symbol_raw: pd.DataFrame) -> dict:
    with engine.connect() as con:
        nifty_raw = pd.read_sql(
            text(
                """
                SELECT year, month, ret_pct
                FROM india.monthly_returns
                WHERE symbol = 'NIFTY 50'
                  AND ret_pct IS NOT NULL
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                ORDER BY year, month
                """
            ),
            con)

    if len(nifty_raw) == 0:
        return {"available": False, "months": [], "genuine_count": 0, "marginal_count": 0, "avg_alpha": None}

    months_out: list[dict] = []
    alphas: list[float] = []
    for m in range(1, 13):
        stock_month = symbol_raw[symbol_raw["month"] == m]
        nifty_month = nifty_raw[nifty_raw["month"] == m]
        if len(nifty_month) == 0:
            continue

        nifty_avg = round(float(nifty_month["ret_pct"].mean()), 2)

        # Overlap fix: restrict the stock's average to the SAME years
        # Nifty has data for (confirmed those years are always a subset of
        # the stock's), not the stock's full history.
        overlap_years = set(nifty_month["year"])
        stock_overlap = stock_month[stock_month["year"].isin(overlap_years)]
        if len(stock_overlap) == 0:
            continue

        stock_avg = round(float(stock_overlap["ret_pct"].mean()), 2)
        alpha = round(stock_avg - nifty_avg, 2)
        edge = "GENUINE" if alpha >= _EDGE_GENUINE else "MARGINAL" if alpha >= _EDGE_MARGINAL else "NONE"
        alphas.append(alpha)
        months_out.append({
            "month": m, "month_name": MONTH_NAMES[m - 1],
            "stock_avg": stock_avg, "nifty_avg": nifty_avg,
            "alpha": alpha, "edge": edge, "overlap_years": len(overlap_years),
        })

    genuine_count = sum(1 for x in months_out if x["edge"] == "GENUINE")
    marginal_count = sum(1 for x in months_out if x["edge"] == "MARGINAL")
    avg_alpha = round(sum(alphas) / len(alphas), 2) if alphas else None

    return {
        "available": True, "months": months_out,
        "genuine_count": genuine_count, "marginal_count": marginal_count, "avg_alpha": avg_alpha,
    }


_TONE_FOR_LABEL = {
    "Aligned": "up",
    "Avoid": "down",
    "Avoid-leaning": "down",
    "Conflicting": "neutral",
    "Weak season": "neutral",
    "Neutral": "neutral",
}


def _build_summary(cur_block: dict, verdict_block: dict, nifty_relative: dict, cur_month: int) -> dict:
    """Headline sentence synthesizing four already-computed signals:
    reliability (confidence_score/win_rate), directional alignment
    (verdict.label, which already folds in the weekly-trend check),
    genuine edge vs Nifty (nifty_relative), and a volatility note for
    position sizing. Reliability and alignment are orthogonal, not
    competing - reliability describes whether the historical average
    itself is trustworthy, alignment describes whether today's trend
    matches that history, so neither overrides the other in the
    headline. The one true override is the statistical gate below:
    under 3 years of data, a seasonal read isn't meaningful at all, so
    everything else is suppressed rather than shown with false
    confidence.
    """
    month_name = cur_block["month_name"]

    if cur_block["confidence_label"] == "Very Weak":
        years = cur_block["years"]
        return {
            "headline": "Not enough history",
            "sentence": f"Only {years} year{'s' if years != 1 else ''} of {month_name} data — not enough to read a seasonal pattern yet.",
            "tone": "neutral",
        }

    reliability_suffix = {
        "Strong": " & reliable",
        "Moderate": "",
        "Weak": ", low confidence",
    }.get(cur_block["confidence_label"], "")
    headline = f"{verdict_block['label']}{reliability_suffix}"

    stats_clause = (
        f"{month_name} has averaged {cur_block['avg_return']:+.1f}% over {cur_block['years']} years "
        f"({cur_block['win_rate']:.0f}% win rate, {cur_block['confidence_score']}/100 confidence)"
    )

    nifty_month = next((m for m in nifty_relative.get("months", []) if m["month"] == cur_month), None)
    edge_clause = ""
    if nifty_month is not None:
        edge_clause = {
            "GENUINE": " with a genuine edge vs Nifty",
            "MARGINAL": " with a marginal edge vs Nifty",
            "NONE": ", though no consistent edge vs Nifty",
        }.get(nifty_month["edge"], "")

    sentence1 = f"{stats_clause}{edge_clause}."

    seasonal_bias, weekly_trend = verdict_block["seasonal_bias"], verdict_block["weekly_trend"]
    if seasonal_bias == "NEUTRAL" or weekly_trend == "NEUTRAL":
        sentence2 = "Weekly trend isn't confirming either way."
    elif seasonal_bias == weekly_trend:
        sentence2 = "Weekly trend confirms."
    else:
        sentence2 = "Weekly trend conflicts with the seasonal read."

    sentence3 = f"Expect ±{cur_block['volatility_std']:.1f}% swings along the way." if cur_block["volatility_std"] is not None else ""

    sentence = " ".join(s for s in [f"{headline} — {sentence1}", sentence2, sentence3] if s)
    tone = _TONE_FOR_LABEL.get(verdict_block["label"], "neutral")

    return {"headline": headline, "sentence": sentence, "tone": tone}


def get_seasonality_detail(symbol: str) -> dict:
    raw = _raw_monthly_returns(symbol)
    if len(raw) == 0:
        return {"error": f"No seasonality data for {symbol}"}

    summary = _aggregate(raw)
    cur_month = datetime.now().month
    cur_row = summary[summary["month"] == cur_month]

    df = load_price_history(symbol)
    if len(df) > 0:
        legacy = get_legacy_verdict(symbol, df)
    else:
        legacy = {"daily": None, "weekly": None, "combined": {"label": "—", "detail": ""}}
    weekly_bucket = _weekly_trend_bucket(legacy.get("weekly"))

    if len(cur_row) == 0:
        seasonal_bias = "NEUTRAL"
        expected_return = None
        cur_block = {
            "month": cur_month, "month_name": MONTH_NAMES[cur_month - 1],
            "bias": "NEUTRAL", "avg_return": None, "win_rate": None, "years": 0,
            "confidence_score": 0, "confidence_label": "Very Weak",
            "volatility_std": None, "volatility_min": None, "volatility_max": None,
        }
    else:
        cr = cur_row.iloc[0]
        seasonal_bias = _seasonal_bias(float(cr["avg_return"]), float(cr["win_rate"]))
        cur_month_raw = raw[raw["month"] == cur_month]
        conf_score, conf_label = _confidence_score(cur_month_raw, summary, cur_month)
        vol_std = round(float(cur_month_raw["ret_pct"].std()), 2) if len(cur_month_raw) >= 3 else None
        vol_min = round(float(cur_month_raw["ret_pct"].min()), 2) if len(cur_month_raw) >= 2 else None
        vol_max = round(float(cur_month_raw["ret_pct"].max()), 2) if len(cur_month_raw) >= 2 else None
        expected_return = float(cr["avg_return"])
        cur_block = {
            "month": cur_month, "month_name": MONTH_NAMES[cur_month - 1],
            "bias": seasonal_bias, "avg_return": expected_return, "win_rate": float(cr["win_rate"]),
            "years": int(cr["years"]),
            "confidence_score": conf_score, "confidence_label": conf_label,
            "volatility_std": vol_std, "volatility_min": vol_min, "volatility_max": vol_max,
        }

    verdict_label, verdict_detail = _VERDICT_MATRIX[(seasonal_bias, weekly_bucket)]
    window_months = [((cur_month - 2) % 12) + 1, cur_month, (cur_month % 12) + 1]
    window = summary[summary["month"].isin(window_months)]
    avg3 = round(float(window["avg_return"].mean()), 2) if len(window) == 3 else None
    verdict_block = {
        "label": verdict_label, "detail": verdict_detail,
        "seasonal_bias": seasonal_bias, "weekly_trend": weekly_bucket,
        "window_3m_months": "-".join(MONTH_NAMES[m - 1] for m in window_months),
        "window_3m_avg_return": avg3,
    }

    if len(df) > 0:
        month_progress = _month_progress(df, expected_return)
    else:
        month_progress = {
            "days_elapsed": 0, "days_total": 0, "days_left": 0, "progress_pct": 0,
            "actual_return_pct": None, "expected_return_pct": expected_return, "ahead_of_pace": None,
        }

    sorted_summary = summary.sort_values("avg_return", ascending=False)
    best_months = sorted_summary.head(3).to_dict("records") if len(summary) >= 6 else []
    worst_months = sorted_summary.tail(3).to_dict("records") if len(summary) >= 6 else []

    cur_month_raw_desc = raw[raw["month"] == cur_month].sort_values("year", ascending=False)
    if len(cur_month_raw_desc) >= 2:
        streak = 0
        for _, row in cur_month_raw_desc.iterrows():
            if row["ret_pct"] > 0:
                streak += 1
            else:
                break
        year_by_year = {
            "month": cur_month, "month_name": MONTH_NAMES[cur_month - 1],
            "years": cur_month_raw_desc[["year", "ret_pct"]].to_dict("records"),
            "positive_years": int((cur_month_raw_desc["ret_pct"] > 0).sum()),
            "negative_years": int((cur_month_raw_desc["ret_pct"] <= 0).sum()),
            "recent_streak": streak,
            "max": round(float(cur_month_raw_desc["ret_pct"].max()), 2),
            "min": round(float(cur_month_raw_desc["ret_pct"].min()), 2),
        }
    else:
        year_by_year = None

    nifty_relative = _nifty_relative(raw)
    history_through = get_master_history_through()

    return {
        "symbol": symbol,
        "progress_as_of": pd.Timestamp(df["DATE"].max()).date().isoformat() if len(df) > 0 else None,
        "history_through": history_through.isoformat() if history_through else None,
        "months": summary.to_dict("records"),
        "summary": _build_summary(cur_block, verdict_block, nifty_relative, cur_month),
        "current_month": cur_block,
        "verdict": verdict_block,
        "month_progress": month_progress,
        "best_months": best_months,
        "worst_months": worst_months,
        "year_by_year": year_by_year,
        "nifty_relative": nifty_relative,
    }
