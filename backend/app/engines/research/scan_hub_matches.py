"""Scan Hub "All Matches" -- a unified, symbol-first view aggregating
all 21 scanners' latest results (SCANNER_REGISTRY's full set, ported
one at a time 2026-08-31 through 2026-09-01; see inside_bar.py through
sr_swave.py). Deliberately NOT a composite/weighted score: "Matched
X / 21" is a transparent count of independent scanner hits, and the
per-row "Scanners" list names exactly which ones -- no blending into a
single ranking number beyond that plain count.

Global-date anchoring (important correctness point, found during
investigation): each of the 21 alert tables' own MAX(as_of_date) can
differ day to day -- a scanner that finds zero matches on a given day
writes no new rows, so its table's own max date silently stays on its
last non-empty day (confirmed live: rvb_breakout_alerts sat one day
behind the other 20 tables when this was built, because RVB Breakout
found nothing that day). Anchoring each table's contribution to ITS
OWN max date would let that stale day's matches bleed into "today"'s
view and would make a genuinely-zero-today scanner look active. The
correct anchor is the single GLOBAL max(as_of_date) across all 21
tables combined -- a table with no rows on that exact date correctly
contributes zero symbols and correctly counts as inactive that day.

OBV/Deliv/Season columns are served from india.scan_hub_symbol_context,
a small daily-precomputed cache table (see
app/engines/data/jobs/compute_scan_hub_context.py) -- not computed live
here. That job reuses compute_symbol_snapshot() (all_index.py), the
same non-composite OBV-trend/delivery-state logic already used by
Indices' constituent tables and symbol_heat, extended from its
existing 764-symbol index-constituent scope to the full scanner-matched
symbol set (investigation found only ~34% overlap between the two).
"""
from __future__ import annotations

from sqlalchemy import text

from app.db.base import engine

# (table name, display name) -- display name matches ScanTileGrid.tsx's
# LIVE_SCANNER_REGISTRY tile names exactly, so the "Scanners" list reads
# the same as the By-Scanner tile grid.
SCANNER_TABLES: list[tuple[str, str]] = [
    ("inside_bar_alerts", "Inside Bar"),
    ("daily_breakout_alerts", "Daily Breakout"),
    ("ema20_alerts", "20 EMA"),
    ("ipo_alerts", "IPO"),
    ("shoot_demand_alerts", "Shoot Demand"),
    ("cup_pattern_alerts", "Cup Pattern"),
    ("big_movers_alerts", "Big Movers"),
    ("consolidation_21d_alerts", "21-Day Consolidation"),
    ("vcp_weekly_alerts", "VCP"),
    ("vcp_daily_alerts", "VCP (Daily)"),
    ("ema20_chartink_alerts", "20 EMA (Chartink)"),
    ("tight_close_3w_alerts", "3-Week Tight Close"),
    ("ppc_alerts", "PPC"),
    ("bullish_swing_alerts", "Bullish Swing"),
    ("rvb_breakout_alerts", "RVB Breakout"),
    ("tight_base_3w_alerts", "3-Week Tight Base"),
    ("setup_alerts", "Setup"),
    ("shortlist_alerts", "Shortlist"),
    ("css_alerts", "CSS"),
    ("ind_strong_alerts", "Industry Strong"),
    ("sr_swave_alerts", "S/R Swing Wave"),
]

SCANNERS_RUN = len(SCANNER_TABLES)


def _global_latest_date_sql() -> str:
    """GREATEST() over every table's own MAX(as_of_date) -- the single
    most recent date any scanner has data for. See module docstring for
    why this, not each table's own max, is the correct anchor."""
    parts = [f"(SELECT MAX(as_of_date) FROM india.{t})" for t, _ in SCANNER_TABLES]
    return f"GREATEST({', '.join(parts)})"


def get_latest_matched_symbols() -> tuple[str | None, set[str]]:
    """Returns (global_latest_date, set of symbols matched by >=1 scanner
    on that date). Used both by the read path here and by
    compute_scan_hub_context.py to know which symbols need an OBV/Deliv/
    Season snapshot."""
    union_parts = [
        f"SELECT symbol FROM india.{t} WHERE as_of_date = :d" for t, _ in SCANNER_TABLES
    ]
    sql = " UNION ".join(union_parts)  # UNION (not ALL) -- de-dupes within a table already

    with engine.connect() as con:
        d = con.execute(text(f"SELECT {_global_latest_date_sql()}")).scalar()
        if d is None:
            return None, set()
        rows = con.execute(text(sql), {"d": d}).fetchall()
    return d.isoformat(), {r[0] for r in rows}


def get_all_matches_page() -> dict:
    """Full All Matches payload: summary counts + one row per matched
    symbol (Matched X/21, Scanners list, OBV/Deliv/Season context).
    No server-side filtering -- the full row set is small (~1-2k rows on
    a typical day) and the frontend does all filtering client-side (min-
    matched slider + OBV/Deliv/Season pills), same pattern Indices'
    IndexConstituentFilters already uses."""
    union_parts = [
        f"SELECT symbol, '{name}' AS scanner_name FROM india.{t} WHERE as_of_date = :d"
        for t, name in SCANNER_TABLES
    ]
    unioned_sql = " UNION ALL ".join(union_parts)

    with engine.connect() as con:
        d = con.execute(text(f"SELECT {_global_latest_date_sql()}")).scalar()
        if d is None:
            return {
                "as_of_date": None,
                "scanners_run": SCANNERS_RUN,
                "active_scanners": 0,
                "total_hits": 0,
                "most_matches": 0,
                "rows": [],
            }

        active_scanners = con.execute(
            text(f"SELECT COUNT(DISTINCT scanner_name) FROM ({unioned_sql}) u"), {"d": d}
        ).scalar()

        rows = con.execute(
            text(
                f"""
                WITH unioned AS ({unioned_sql}),
                     grouped AS (
                         SELECT symbol,
                                COUNT(DISTINCT scanner_name) AS matched_count,
                                array_agg(DISTINCT scanner_name ORDER BY scanner_name) AS scanners
                         FROM unioned
                         GROUP BY symbol
                     )
                SELECT g.symbol, g.matched_count, g.scanners,
                       c.ltp, c.chg_pct, c.rsi, c.sector,
                       c.obv_trend, c.divergence, c.deliv_pct, c.deliv_avg_20d,
                       c.deliv_state, c.seasonality_return, c.seasonality_win_rate,
                       c.seasonality_years
                FROM grouped g
                LEFT JOIN india.scan_hub_symbol_context c ON c.symbol = g.symbol
                ORDER BY g.matched_count DESC, g.symbol ASC
                """
            ),
            {"d": d},
        ).mappings().all()

    row_list = [dict(r) for r in rows]
    most_matches = max((r["matched_count"] for r in row_list), default=0)

    return {
        "as_of_date": d.isoformat(),
        "scanners_run": SCANNERS_RUN,
        "active_scanners": int(active_scanners or 0),
        "total_hits": len(row_list),
        "most_matches": most_matches,
        "rows": row_list,
    }
