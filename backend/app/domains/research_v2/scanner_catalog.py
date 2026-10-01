"""The user's scanner catalogue, kept separate from derived trade analysis.

Each catalogue entry is a source. A source scanner may be a Chartink URL
whose result is imported as an immutable snapshot, or one of the eleven
verbatim formulas the user supplied. The combined radar is built later as a
deduplicated *view* across these records; it never rewrites a source result.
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

    def to_dict(self) -> dict[str, str | None]:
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
    )
    for item in SCANNER_DEFINITIONS
)

SCANNER_CATALOG: tuple[ScannerCatalogItem, ...] = CHARTINK_SCANNERS + CUSTOM_SCANNERS
SCANNER_CATALOG_BY_ID = {item.scanner_id: item for item in SCANNER_CATALOG}

assert len(SCANNER_CATALOG) == 33
