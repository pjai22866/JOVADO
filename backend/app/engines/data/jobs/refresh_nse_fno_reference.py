"""Validated official daily F&O references, independent of the legacy cache.

The whole published file is imported, including options. Importing just its
futures would advance the legacy bridge's date watermark past missing options.
No live prices, Telegram messages or research scans are produced here.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import zipfile
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import SessionLocal, engine
from app.db.models.fo import FoOi
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.services.market_data_freshness import latest_completed_market_date

PROVIDER = "NSE_UDIFF_FO_FINAL"
URL_TEMPLATE = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{yyyymmdd}_F_0000.csv.zip"
MAX_COMPRESSED_BYTES = 32 * 1024 * 1024
MAX_EXPANDED_BYTES = 64 * 1024 * 1024
MINIMUM_ROWS = 10000
MINIMUM_STOCK_FUTURES_SYMBOLS = 100
MINIMUM_COVERAGE_RATIO = Decimal("0.80")
INSTRUMENTS = {"STF", "IDF", "STO", "IDO"}
FUTURES = {"STF", "IDF"}


class NseFnoValidationError(ValueError):
    pass


def _decimal(raw, field, *, signed=False):
    try:
        value = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise NseFnoValidationError(f"Invalid {field}") from exc
    if not value.is_finite() or (not signed and value < 0):
        raise NseFnoValidationError(f"Invalid {field}")
    return value


def _integer(raw, field, *, signed=False):
    value = _decimal(raw, field, signed=signed)
    if value != value.to_integral_value() or abs(value) > 9223372036854775807:
        raise NseFnoValidationError(f"Invalid integer {field}")
    return int(value)


def _date(raw, field):
    try:
        return date.fromisoformat(str(raw).strip())
    except ValueError as exc:
        raise NseFnoValidationError(f"Invalid {field}") from exc


def parse_nse_fno_zip(raw: bytes, market_date: date) -> list[dict]:
    """Reject a malformed/partial file before allowing any canonical write."""
    if not raw or len(raw) > MAX_COMPRESSED_BYTES:
        raise NseFnoValidationError("Empty or oversized F&O archive")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files = archive.infolist()
            if len(files) != 1 or files[0].is_dir() or not files[0].filename.lower().endswith(".csv"):
                raise NseFnoValidationError("Expected exactly one F&O CSV")
            if files[0].file_size > MAX_EXPANDED_BYTES:
                raise NseFnoValidationError("Expanded F&O archive is too large")
            content = archive.read(files[0]).decode("utf-8-sig")
    except (zipfile.BadZipFile, UnicodeError, RuntimeError) as exc:
        raise NseFnoValidationError("Invalid F&O ZIP/CSV") from exc
    reader = csv.DictReader(io.StringIO(content))
    names = {str(name).strip().upper() for name in reader.fieldnames or []}
    required = {"FININSTRMTP", "TCKRSYMB", "XPRYDT", "STRKPRIC", "OPTNTP", "CLSPRIC", "OPNINTRST", "CHNGINOPNINTRST", "TTLTRADGVOL"}
    if len(names) != len(reader.fieldnames or []) or not required <= names or not ({"TRADDT", "BIZDT"} & names):
        raise NseFnoValidationError("Missing official F&O columns or business date")
    payload, seen = [], set()
    for original in reader:
        if None in original or any(value is None for value in original.values()):
            raise NseFnoValidationError("Truncated or malformed F&O CSV row")
        row = {key.strip().upper(): value.strip() for key, value in original.items()}
        for field in ("TRADDT", "BIZDT"):
            if field in names and _date(row[field], field) != market_date:
                raise NseFnoValidationError("F&O file business date does not match requested session")
        if ("SGMT" in names and row["SGMT"].upper() != "FO") or ("SRC" in names and row["SRC"].upper() != "NSE"):
            raise NseFnoValidationError("Not an NSE F&O file")
        instrument = row["FININSTRMTP"].upper()
        if instrument not in INSTRUMENTS:
            raise NseFnoValidationError("Unknown F&O instrument type")
        symbol = row["TCKRSYMB"].upper()
        if not symbol or len(symbol) > 50 or any(ord(c) < 32 for c in symbol):
            raise NseFnoValidationError("Invalid F&O symbol")
        expiry = _date(row["XPRYDT"], "expiry")
        if expiry < market_date:
            raise NseFnoValidationError("Expired instrument in requested F&O session")
        option_type = row["OPTNTP"].upper()
        strike_raw = row["STRKPRIC"]
        if instrument in FUTURES:
            if option_type not in {"", "XX"} or (strike_raw and _decimal(strike_raw, "strike") != 0):
                raise NseFnoValidationError("Futures row contains an option strike/type")
            strike, option_type = None, "XX"
        else:
            strike = _decimal(strike_raw, "strike")
            if strike <= 0 or option_type not in {"CE", "PE"}:
                raise NseFnoValidationError("Invalid option strike/type")
        close = _decimal(row["CLSPRIC"], "close")
        if instrument in FUTURES and close <= 0:
            raise NseFnoValidationError("Futures reference close must be positive")
        key = (symbol, instrument, expiry, strike, option_type)
        if key in seen:
            raise NseFnoValidationError("Duplicate F&O contract in published file")
        seen.add(key)
        payload.append(dict(date=market_date, symbol=symbol, instrument=instrument,
            expiry=expiry, strike=strike, option_type=option_type, close=close,
            oi=_integer(row["OPNINTRST"], "open interest"),
            chg_oi=_integer(row["CHNGINOPNINTRST"], "OI change", signed=True),
            volume=_integer(row["TTLTRADGVOL"], "volume")))
    symbols = {row["symbol"] for row in payload if row["instrument"] == "STF"}
    kinds = {row["instrument"] for row in payload}
    if len(payload) < MINIMUM_ROWS or len(symbols) < MINIMUM_STOCK_FUTURES_SYMBOLS or not INSTRUMENTS <= kinds:
        raise NseFnoValidationError("Insufficient full-file F&O coverage; refusing partial import")
    return payload


def _archive_path(market_date):
    configured = os.getenv("JOVADO_NSE_FNO_ARCHIVE_DIR")
    root = Path(configured).expanduser() if configured else Path.home() / "Library/Application Support/JOVADO/data-archive/nse"
    return root / f"nse-fno-bhavcopy-{market_date.isoformat()}.csv.zip"


def download_nse_fno_zip(market_date: date) -> bytes:
    """Bounded official archive request; no broker authentication involved."""
    url = URL_TEMPLATE.format(yyyymmdd=market_date.strftime("%Y%m%d"))
    with httpx.Client(timeout=30.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/zip,*/*"}) as client:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > MAX_COMPRESSED_BYTES:
                    raise NseFnoValidationError("Downloaded F&O archive is too large")
    return bytes(raw)


def _previous_coverage(market_date):
    with SessionLocal() as db:
        prior = db.scalar(select(func.max(FoOi.date)).where(FoOi.date < market_date))
        if not prior:
            return 0, set()
        count = db.scalar(select(func.count()).select_from(FoOi).where(FoOi.date == prior)) or 0
        symbols = set(db.scalars(select(FoOi.symbol).where(FoOi.date == prior, FoOi.instrument.in_(("STF", "FUTSTK")))).all())
        return count, symbols


def validate_reference_coverage(payload, prior_count=0, prior_symbols=None):
    symbols = {row["symbol"] for row in payload if row["instrument"] == "STF"}
    prior_symbols = prior_symbols or set()
    if prior_count and len(payload) < Decimal(prior_count) * MINIMUM_COVERAGE_RATIO:
        raise NseFnoValidationError("F&O row coverage is below 80% of the previous session")
    if prior_symbols and len(symbols & prior_symbols) < Decimal(len(prior_symbols)) * MINIMUM_COVERAGE_RATIO:
        raise NseFnoValidationError("F&O stock-futures symbol coverage is below 80% of the previous session")


def promote_nse_fno_rows(payload):
    """One transaction across every chunk: a failure rolls the whole file back."""
    with engine.begin() as connection:
        for offset in range(0, len(payload), 2000):
            statement = pg_insert(FoOi).values(payload[offset:offset+2000])
            statement = statement.on_conflict_do_update(constraint="uq_india_fo_oi_natural_key",
                set_={name: getattr(statement.excluded, name) for name in ("oi", "chg_oi", "volume", "close")})
            connection.execute(statement)


def refresh_nse_fno_reference(market_date: date | None = None, *, source_path: str | Path | None = None) -> dict:
    """Fetch/validate/promote one completed official session without live writes."""
    expected, calendar_note = latest_completed_market_date()
    market_date = market_date or expected
    result = {"provider": PROVIDER, "market_date": market_date.isoformat() if market_date else None}
    try:
        if not market_date or not expected or calendar_note or market_date > expected:
            raise NseFnoValidationError("A verified completed NSE session is required")
        if build_nse_capital_market_calendar(market_date.year).session_for(market_date) is None:
            raise NseFnoValidationError("Requested date is not an NSE trading session")
        destination = _archive_path(market_date)
        candidate = Path(source_path) if source_path is not None else destination if destination.is_file() else None
        if candidate:
            if candidate.stat().st_size > MAX_COMPRESSED_BYTES:
                raise NseFnoValidationError("F&O source archive is too large")
            raw = candidate.read_bytes()
        else:
            raw = download_nse_fno_zip(market_date)
        try:
            payload = parse_nse_fno_zip(raw, market_date)
        except NseFnoValidationError:
            if source_path is not None or candidate is None:
                raise
            # A damaged local audit copy is not a permanent provider outage.
            # The explicit recovery source remains strict; only an internal
            # cache miss/corruption can trigger one official replacement.
            raw = download_nse_fno_zip(market_date)
            payload = parse_nse_fno_zip(raw, market_date)
        prior_count, prior_symbols = _previous_coverage(market_date)
        validate_reference_coverage(payload, prior_count, prior_symbols)
        archive = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_suffix(destination.suffix + ".tmp")
            temporary.write_bytes(raw)
            temporary.replace(destination)
            archive.update(path=str(destination), status="SAVED")
        except OSError as exc:
            archive.update(status="UNAVAILABLE", reason=type(exc).__name__)
        promote_nse_fno_rows(payload)
        return {**result, "status": "COMPLETED", "accepted_rows": len(payload),
            "stock_futures_symbols": len({row["symbol"] for row in payload if row["instrument"] == "STF"}),
            "instruments": dict(Counter(row["instrument"] for row in payload)),
            "source_url": URL_TEMPLATE.format(yyyymmdd=market_date.strftime("%Y%m%d")),
            "prior_rows": prior_count, "raw_archive": archive,
            "scope": "Complete official daily F&O file, including options; current quotes remain separate."}
    except Exception as exc:
        return {**result, "status": "UNAVAILABLE", "reason": f"{type(exc).__name__}: {exc}"[:1000]}
