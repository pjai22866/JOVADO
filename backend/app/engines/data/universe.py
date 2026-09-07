"""Universe composition helpers shared across the daily batch jobs
(recompute_verdicts, pattern_alerts, staircase_alerts) — currently just
the ETF exclusion, but the natural home for any future universe-wide
filtering all three jobs need in common.

ETF exclusion background: Smart Engine's inputs (delivery%,
institutional score, sector) aren't meaningful for ETFs — an ETF's
delivery% reflects authorized-participant creation/redemption
arbitrage, not retail-vs-institutional accumulation, so verdict scoring
and the delivery-pattern alert jobs (pattern_alerts, staircase_alerts)
all produce false signals on them. Confirmed in practice, not just in
theory: MOSILVER (Motilal Oswal Silver ETF) was flagged by
staircase_alerts before this exclusion existed.

Filter design, verified against live data before building: a bare
`symbol ILIKE '%ETF%'` both under- and over-matches — misses BeES-
branded funds (NIFTYBEES, GOLDBEES, ...) and every AMC's
[prefix][asset-name] funds (AXISGOLD, KOTAKMID50, ICICIB22, ...), and
false-positives on "JETFREIGHT" (a real company, matches '%ETF%' only
via substring collision). The fix is a two-part rule: a symbol only
counts as an ETF if it (a) has NO clean india.nse_symbols record —
every verified real ETF/fund in this dataset lacks one, while every
verified false-positive keyword match (JETFREIGHT, Goldiam
International, PNB Gilts, Silver Touch Technologies, ...) DOES have
one — AND (b) matches one of the known ETF/fund name patterns below.
"""
from __future__ import annotations

from sqlalchemy import text

from app.db.base import engine

# Keyword-substring patterns, safe ONLY because they're gated by "missing
# from nse_symbols" below — on their own, several of these (GOLD, SILVER,
# NIFTY, GILT...) collide with real company names (Goldiam International,
# PNB Gilts, Silver Touch Technologies, ...), all of which DO have a clean
# nse_symbols record and are correctly excluded from this match by the gate.
_ETF_NAME_PATTERNS = [
    "ETF", "BEES", "GOLD", "SILVER", "NIFTY", "SENSEX", "MIDCAP", "SMALLCAP",
    "LIQUID", "GILT", "NEXT50", "CPSE", "BHARAT22", "SDL", "MOM100", "MAFANG",
    "MON100", "HDFCNIF", "KOTAKNIF", "KOTAKMID", "MONIFTY", "MOSILVER",
    "MOGOLD", "ICICIB22",
    # Smart-beta / factor-fund family (added 2026-08-27 — LOWVOL1,
    # SBIMIDMOM, HDFCBSE500, MSCIINDIA were slipping through and
    # dominating Pattern Alerts' recurrence-tracking top list). Each
    # verified against the live india.nse_symbols table before adding:
    # zero collisions with any currently-recognized real symbol (the
    # only exception is "GROWW" itself, a real listed entity — already
    # safe since it's IN nse_symbols and so never reaches this keyword
    # check at all, same gating logic as this list's own header comment
    # describes for GOLD/SILVER/NIFTY above). Live-checked: 86 symbols
    # across india.prices newly caught by this addition, including all
    # 4 named examples.
    "GROWW", "LOWVOL", "LOVOL", "MOM", "BSE500", "MSCI",
    "PSUBANK", "PSUBK", "BANKPSU", "PVTBAN", "NV20", "TOP20", "TOP10ADD",
    "TOP100CASE", "EQUAL50", "EQUAL200", "QUALITY30", "VALUEAXIS",
    "MID150", "SMALL250",
]


def get_etf_excluded_symbols() -> set[str]:
    """Symbols to exclude from Smart Engine verdict scoring and the
    delivery-pattern alert jobs. Recomputed fresh from the current
    universe on every call (one cheap query) rather than cached, since
    india.prices can gain/lose symbols as new instruments list."""
    like_clause = " OR ".join(f"p.symbol ILIKE '%{kw}%'" for kw in _ETF_NAME_PATTERNS)
    query = f"""
        SELECT DISTINCT p.symbol FROM india.prices p
        LEFT JOIN india.nse_symbols n ON p.symbol = n.symbol
        WHERE n.symbol IS NULL AND ({like_clause})
    """
    with engine.connect() as con:
        rows = con.execute(text(query)).fetchall()
    return {r[0] for r in rows}
