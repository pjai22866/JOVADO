"""Validated NSE EOD import for JOVADO's canonical daily-price master.

NSE is the preferred source for completed cash-market OHLCV and delivery.
The legacy SQLite dashboard remains a fallback; it is deliberately not mixed
field-by-field with this import.  A candidate file must pass coverage and
OHLC checks before it can replace a date in ``india.prices``.
"""
from __future__ import annotations

import csv
import hashlib
import io
import logging
import os
from pathlib import Path
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import SessionLocal, engine
from app.db.models.prices import Price
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.services.market_data_freshness import latest_completed_market_date

logger = logging.getLogger(__name__)

PROVIDER = "nse_full_bhavcopy"
# This archive path is intentionally configurable: NSE occasionally changes
# publication paths/formats, and an ops change must not require a code edit.
# This is the exact archive route used by the proven legacy dashboard.  It
# remains configurable because NSE occasionally changes publication paths.
DEFAULT_URL_TEMPLATE = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv"
MINIMUM_ACCEPTED_ROWS = 200
MINIMUM_COVERAGE_RATIO = 0.80
_CASH_SERIES = {"EQ", "BE", "BZ", "SM", "ST", "SZ", "IV", "RR"}  # RR: listed REIT units, present in index constituents.


def _archive_root() -> Path:
    """One audit copy per verified NSE session; never another price store.

    The canonical, queryable data remains ``india.prices``. This file is only
    the original NSE evidence for a future investigation or provider-format
    check, and lives outside the source checkout so app updates cannot delete
    it.
    """
    configured = os.getenv("JOVADO_NSE_ARCHIVE_DIR")
    return Path(configured).expanduser() if configured else Path.home() / "Library/Application Support/JOVADO/data-archive/nse"


def _archive_verified_raw(market_date: date, raw: str) -> dict:
    """Atomically retain the exact accepted provider file for one session."""
    root = _archive_root()
    root.mkdir(parents=True, exist_ok=True)
    destination = root / f"nse-full-bhavcopy-{market_date.isoformat()}.csv"
    temporary = destination.with_suffix(".csv.tmp")
    encoded = raw.encode("utf-8")
    temporary.write_bytes(encoded)
    temporary.replace(destination)
    return {
        "path": str(destination),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
    }


class NseEodValidationError(ValueError):
    """The downloaded file is not safe to promote into the master table."""


@dataclass(frozen=True)
class NseEodRow:
    symbol: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    deliv_pct: Decimal | None
    deliv_qty: int | None = None
    series: str | None = None


def _value(row: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip() not in {"", "-", "NA", "N/A"}:
            return str(value).strip()
    return None


def _decimal(value: str | None, field: str) -> Decimal:
    if value is None:
        raise NseEodValidationError(f"missing {field}")
    try:
        return Decimal(value.replace(",", ""))
    except InvalidOperation as exc:
        raise NseEodValidationError(f"invalid {field}: {value!r}") from exc


def _integer(value: str | None, field: str) -> int:
    decimal = _decimal(value, field)
    if decimal < 0 or decimal != decimal.to_integral_value():
        raise NseEodValidationError(f"invalid {field}: {value!r}")
    return int(decimal)


def parse_nse_eod_csv(content: str) -> list[NseEodRow]:
    """Normalize NSE's published full-bhavcopy column variants."""
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise NseEodValidationError("NSE file has no header")
    normalized_rows: list[NseEodRow] = []
    seen_symbols: set[str] = set()
    rejected = 0
    for original in reader:
        row = {str(key).strip().upper(): (value or "").strip() for key, value in original.items() if key}
        series = (_value(row, "SERIES") or "").upper()
        if series not in _CASH_SERIES:
            continue
        symbol = (_value(row, "SYMBOL", "TCKR_SYMB") or "").upper()
        if not symbol:
            rejected += 1
            continue
        try:
            opened = _decimal(_value(row, "OPEN_PRICE", "OPEN"), "open")
            high = _decimal(_value(row, "HIGH_PRICE", "HIGH"), "high")
            low = _decimal(_value(row, "LOW_PRICE", "LOW"), "low")
            close = _decimal(_value(row, "CLOSE_PRICE", "CLOSE"), "close")
            volume = _integer(_value(row, "TTL_TRD_QNTY", "TOTTRDQTY", "VOLUME"), "volume")
            delivery_raw = _value(row, "DELIV_PER", "DELIV_PERC", "DELIVERY_PCT")
            delivery = _decimal(delivery_raw, "delivery") if delivery_raw is not None else None
            quantity_raw = _value(row, "DELIV_QTY")
            quantity = _integer(quantity_raw, "deliverable quantity") if quantity_raw is not None else None
            if quantity is not None and not 0 <= quantity <= volume:
                raise NseEodValidationError("deliverable quantity outside traded volume")
            if min(opened, high, low, close) <= 0 or high < max(opened, close, low) or low > min(opened, close, high):
                raise NseEodValidationError("invalid OHLC range")
            if delivery is not None and not Decimal("0") <= delivery <= Decimal("100"):
                raise NseEodValidationError("delivery percent outside 0-100")
        except NseEodValidationError:
            rejected += 1
            continue
        if symbol in seen_symbols:
            raise NseEodValidationError(f"duplicate cash symbol in NSE file: {symbol}")
        seen_symbols.add(symbol)
        normalized_rows.append(NseEodRow(symbol, opened, high, low, close, volume, delivery, quantity, series))
    if len(normalized_rows) < MINIMUM_ACCEPTED_ROWS:
        raise NseEodValidationError(
            f"only {len(normalized_rows)} usable cash rows ({rejected} rejected); refusing partial file"
        )
    return normalized_rows


def _nse_url(market_date: date) -> str:
    template = os.getenv("JOVADO_NSE_EOD_URL_TEMPLATE", DEFAULT_URL_TEMPLATE)
    return template.format(
        ddmmyyyy=market_date.strftime("%d%m%Y"),
        yyyymmdd=market_date.strftime("%Y%m%d"),
    )


def _download_csv(market_date: date, client: httpx.Client | None = None) -> str:
    own_client = client is None
    client = client or httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (compatible; JOVADO/1.0; EOD validation)", "Accept": "text/csv,*/*"},
    )
    try:
        # NSE commonly expects an established first-party session before an
        # archive download.  Mirror the mature legacy fetcher's warm-up; a
        # warm-up failure alone is not fatal because the archive request is
        # still the actual test of availability.
        for warmup_url in ("https://www.nseindia.com", "https://www.nseindia.com/all-reports"):
            try:
                client.get(warmup_url)
            except httpx.HTTPError:
                logger.info("NSE EOD warm-up unavailable: %s", warmup_url)
        response = client.get(_nse_url(market_date))
        response.raise_for_status()
        return response.text
    finally:
        if own_client:
            client.close()


def _previous_price_coverage(db, market_date: date) -> int | None:
    prior = db.scalar(select(func.max(Price.date)).where(Price.date < market_date))
    if prior is None:
        return None
    return db.scalar(select(func.count()).select_from(Price).where(Price.date == prior)) or None


def refresh_nse_eod_prices(market_date: date | None = None) -> dict:
    """Promote one complete, validated NSE EOD batch into canonical prices.

    Returns ``FALLBACK_REQUIRED`` instead of raising for provider/validation
    problems so the caller can safely use the legacy source for that date.
    """
    if market_date is None:
        market_date, note = latest_completed_market_date()
        if market_date is None:
            return {"status": "FALLBACK_REQUIRED", "reason": note or "No completed market date."}
    try:
        raw = _download_csv(market_date)
        rows = parse_nse_eod_csv(raw)
        with SessionLocal() as db:
            prior_coverage = _previous_price_coverage(db, market_date)
        minimum_coverage = max(MINIMUM_ACCEPTED_ROWS, int((prior_coverage or 0) * MINIMUM_COVERAGE_RATIO))
        if len(rows) < minimum_coverage:
            raise NseEodValidationError(
                f"coverage {len(rows)} is below required {minimum_coverage} based on prior session"
            )

        # Archive only once the exact response has passed every validation.
        # A disk/archive problem never turns a valid official price source
        # into a false data outage; it is exposed in the refresh summary.
        try:
            raw_archive = _archive_verified_raw(market_date, raw)
        except OSError as archive_error:
            logger.warning("NSE EOD raw archive unavailable for %s: %s", market_date, archive_error)
            raw_archive = {"status": "UNAVAILABLE", "reason": f"{type(archive_error).__name__}: {archive_error}"}

        payload = [
            {"symbol": row.symbol, "date": market_date, "open": row.open, "high": row.high,
             "low": row.low, "close": row.close, "volume": row.volume, "deliv_pct": row.deliv_pct, "deliv_qty": row.deliv_qty, "series": row.series}
            for row in rows
        ]
        with engine.begin() as connection:
            statement = pg_insert(Price).values(payload)
            statement = statement.on_conflict_do_update(
                index_elements=["symbol", "date"],
                set_={name: getattr(statement.excluded, name) for name in ("open", "high", "low", "close", "volume", "deliv_pct", "deliv_qty", "series")},
            )
            connection.execute(statement)
        details = {
            "url": _nse_url(market_date),
            "prior_coverage": prior_coverage,
            "minimum_coverage": minimum_coverage,
            "raw_archive": raw_archive,
        }
        return {"status": "COMPLETED", "market_date": market_date.isoformat(), "accepted_rows": len(rows), "provider": PROVIDER, **details}
    except Exception as exc:
        logger.warning("NSE EOD refresh needs legacy fallback for %s: %s", market_date, exc)
        return {"status": "FALLBACK_REQUIRED", "market_date": market_date.isoformat(), "provider": PROVIDER, "reason": f"{type(exc).__name__}: {exc}"}


def recover_missing_eod_sessions(target: date | None, *, batch_size: int = 5) -> dict:
    """Retry absent market-wide files from the SMA 200 crossover window."""
    if target is None:
        return {"checked": 0, "recovered": [], "pending": []}
    dates = [
        session.trading_date
        for calendar_year in (target.year - 1, target.year)
        for session in _verified_sessions(calendar_year)
        if session.trading_date < target
    ][-200:]
    with SessionLocal() as db:
        present = set(db.scalars(select(Price.date).where(Price.date.in_(dates)).distinct()))
    missing = [day for day in reversed(dates) if day not in present]
    recovered = [
        day for day in missing[:batch_size]
        if refresh_nse_eod_prices(day).get("status") == "COMPLETED"
    ]
    return {"checked": len(dates), "recovered": recovered,
            "pending": [day for day in missing if day not in recovered]}


def _verified_sessions(year: int):
    try:
        return build_nse_capital_market_calendar(year).sessions
    except ValueError:
        return ()
