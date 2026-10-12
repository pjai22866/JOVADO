"""The user's scanner catalogue, kept separate from derived trade analysis.

Each catalogue entry is a source. A source scanner may be a JOVADO-native
engine, a Chartink URL whose result is imported as an immutable snapshot, or
one of the user-supplied formulas. The combined radar is
built later as a deduplicated *view* across these records; it never rewrites a
source result.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .external_scanners import SCANNER_DEFINITIONS


@dataclass(frozen=True)
class ScannerCatalogItem:
    scanner_id: str
    label: str
    source_type: str
    timeframe: str
    source_url: str | None
    purpose: str
    duplicate_of: str | None = None
    requires: tuple[str, ...] = ()
    history_days: int = 365

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


_CHARTINK_SCANNERS: tuple[tuple[str, str, str, str], ...] = (
    ("chartink_01_setup", "Setup Scan", "1D", "https://chartink.com/screener/setup-scan-as-if-marketinout"),
    ("chartink_02_shortlist", "Shortlist Scan", "1D", "https://chartink.com/screener/shortlist-scan-as-if-marketinout-2"),
    ("chartink_03_css", "CSS Scan", "1D", "https://chartink.com/screener/css-scan"),
    ("chartink_04_ipo", "IPO Stocks", "1D", "https://chartink.com/screener/ipo-stocks-41"),
    ("chartink_05_industry_strong", "Industry Strong", "1D", "https://chartink.com/screener/ind-strong-scan"),
    ("chartink_06_cdr_strong", "CDR Strong", "1D", "https://chartink.com/screener/cdr-strong"),
    ("chartink_07_big_movers", "Big Movers", "1D", "https://chartink.com/screener/big-movers-52"),
    ("chartink_08_cdr_weak", "CDR Weak", "1D", "https://chartink.com/screener/cdr-weak"),
    ("chartink_09_ema_cross", "10 EMA / 21 EMA Crossover", "1D", "https://chartink.com/screener/10-ema-crossover-21-day-ema-65"),
    ("chartink_10_sunil_gurjar", "Sunil Gurjar", "1D", "https://chartink.com/screener/sunil-gurjar-64"),
    ("chartink_11_abct", "Revised ABCT System", "1D", "https://chartink.com/screener/revised-abct-system-1"),
    ("chartink_12_hourly_squeeze", "Hourly Squeeze Breakout", "1H", "https://chartink.com/screener/squeeze-hourly-breakout"),
    ("chartink_13_daily_squeeze", "Daily Squeeze Breakout", "1D", "https://chartink.com/screener/squeeze-brekout"),
    ("chartink_14_cup", "Cup Pattern", "1D", "https://chartink.com/screener/cup-pattern-2328"),
    ("chartink_15_weekly_adx", "Weekly ADX Rising", "1W", "https://chartink.com/screener/adx-rising-from-20-weekly-24"),
    ("chartink_16_breakout", "Breakout Stocks", "1D", "https://chartink.com/screener/breakout-stocks-6112364"),
    ("chartink_17_demand_zone", "Demand Zone", "1D", "https://chartink.com/screener/copy-shoot-from-demand-zone-6"),
    ("chartink_18_conversion", "Conversion", "1D", "https://chartink.com/screener/copy-conversion-2-1494"),
    ("chartink_19_sr_school_a", "S/R Trading School A", "1D", "https://chartink.com/screener/copy-sr-trading-school-17741"),
    ("chartink_20_sr_school_b", "S/R Trading School B", "1D", "https://chartink.com/screener/copy-sr-trading-school-17740"),
    ("chartink_21_hourly_bo", "ChatGPT Hourly Breakout", "1H", "https://chartink.com/screener/chatgpt-hourly-bo"),
    ("chartink_22_three_week_tight", "3-Week Tight Close", "1W", "https://chartink.com/screener/3-week-tight-close-380"),
)


# The Scan Hub already owns these 20 local engines.  Exposing them here lets
# Scanner Workspace run the same verified engines and inspect their results
# without relying on an external website.
_NATIVE_SCANNERS: tuple[tuple[str, str, str, str], ...] = (
    ("native_01_consolidation_21d", "21-Day Consolidation", "1D", "21-day consolidation breakout"),
    ("native_02_vcp_weekly", "VCP", "1W", "Weekly volatility contraction pattern"),
    ("native_03_vcp_daily", "VCP (Daily)", "1D", "Daily volatility contraction pattern"),
    ("native_04_rvb_breakout", "RVB Breakout", "1D", "RVB-band breakout"),
    ("native_05_tight_base_3w", "3-Week Tight Base", "1W", "Prior three-week tight base"),
    ("native_06_inside_bar", "Inside Bar", "1D", "Liquid inside-bar setup"),
    ("native_07_shoot_demand", "Shoot Demand", "1D", "Demand-zone reversal setup"),
    ("native_08_daily_breakout", "Daily Breakout", "1D", "Daily breakout"),
    ("native_09_ema20", "20 EMA", "1D", "20 EMA continuation"),
    ("native_10_tight_close_3w", "3-Week Tight Close", "1W", "Three-week tight-close setup"),
    ("native_11_cup_pattern", "Cup Pattern", "1D", "52-week high cup pattern"),
    ("native_12_setup", "Setup", "1D", "Setup scan"),
    ("native_13_shortlist", "Shortlist", "1D", "Shortlist scan"),
    ("native_14_css", "CSS", "1D", "CSS scan"),
    ("native_15_industry_strong", "Industry Strong", "1D", "Industry-strength scan"),
    ("native_16_ppc", "PPC", "1D", "PPC scan"),
    ("native_17_big_movers", "Big Movers", "1D", "High-momentum movers"),
    ("native_18_sr_swave", "S/R Swing Wave", "1D", "Support/resistance swing wave"),
    ("native_19_bullish_swing", "Bullish Swing", "1D", "Bullish swing setup"),
    ("native_20_ipo", "IPO", "1D", "Recent-listing scan"),
)

NATIVE_SCANNERS: tuple[ScannerCatalogItem, ...] = tuple(
    ScannerCatalogItem(
        scanner_id=scanner_id,
        label=label,
        source_type="native_engine",
        timeframe=timeframe,
        source_url=None,
        purpose=purpose,
    )
    for scanner_id, label, timeframe, purpose in _NATIVE_SCANNERS
)


CHARTINK_SCANNERS: tuple[ScannerCatalogItem, ...] = tuple(
    ScannerCatalogItem(
        scanner_id=scanner_id,
        label=label,
        source_type="chartink_snapshot",
        timeframe=timeframe,
        source_url=url,
        purpose="Raw Chartink membership snapshot. Imported unchanged; never silently recomputed.",
    )
    for scanner_id, label, timeframe, url in _CHARTINK_SCANNERS
)

CUSTOM_SCANNERS: tuple[ScannerCatalogItem, ...] = tuple(
    ScannerCatalogItem(
        scanner_id=item.scanner_id,
        label=item.label,
        source_type="user_formula",
        timeframe=item.timeframe,
        source_url=None,
        purpose=item.purpose,
        duplicate_of=item.duplicate_of,
        requires=item.requires,
        history_days=item.history_days,
    )
    # Rule 06 is an explicitly recorded source duplicate of Rule 05.  It is
    # retained in the formula library for auditability, but never exposed as a
    # second active scanner or run again in the user's workspace.
    for item in SCANNER_DEFINITIONS
    if item.duplicate_of is None
)

SCANNER_CATALOG: tuple[ScannerCatalogItem, ...] = NATIVE_SCANNERS + CUSTOM_SCANNERS + CHARTINK_SCANNERS
SCANNER_CATALOG_BY_ID = {item.scanner_id: item for item in SCANNER_CATALOG}

assert len(NATIVE_SCANNERS) == 20
assert len(CUSTOM_SCANNERS) == 20
assert len(SCANNER_CATALOG) == 62
