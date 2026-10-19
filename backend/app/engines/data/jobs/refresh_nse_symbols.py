"""Refresh JOVADO's one canonical NSE equity symbol master.

The daily bhavcopy tells us which symbols traded on one session.  This job
adds the official listing name, series and date-of-listing reference without
creating another copy per scanner, Research screen or Telegram command.
Existing Upstox instrument keys are deliberately preserved.
"""
from __future__ import annotations

import csv
import io
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.nse_symbols import NseSymbol

logger = logging.getLogger(__name__)

PROVIDER = "nse_equity_security_list"
DEFAULT_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
MINIMUM_ACCEPTED_ROWS = 200


class NseSymbolValidationError(ValueError):
    """The official reference file cannot safely update the universe."""


@dataclass(frozen=True)
class NseSymbolRow:
    symbol: str
    name: str | None
    series: str | None
    listed: date | None


def _value(row: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip() not in {"", "-", "NA", "N/A"}:
            return str(value).strip()
    return None


def _listed_date(value: str | None) -> date | None:
    if value is None:
        return None
    for format_string in ("%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, format_string).date()
        except ValueError:
            continue
    raise NseSymbolValidationError(f"unrecognised NSE listing date: {value!r}")


def parse_nse_symbol_csv(content: str) -> list[NseSymbolRow]:
    """Parse the official EQUITY_L listing file without trusting its shape."""
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise NseSymbolValidationError("NSE security master has no header")
    rows: list[NseSymbolRow] = []
    seen: set[str] = set()
    for original in reader:
        row = {str(key).strip().upper(): (value or "").strip() for key, value in original.items() if key}
        symbol = (_value(row, "SYMBOL") or "").upper()
        if not symbol:
            continue
        if symbol in seen:
            raise NseSymbolValidationError(f"duplicate symbol in NSE security master: {symbol}")
        seen.add(symbol)
        rows.append(
            NseSymbolRow(
                symbol=symbol,
                name=_value(row, "NAME OF COMPANY", "NAME"),
                series=(_value(row, "SERIES") or "").upper() or None,
                listed=_listed_date(_value(row, "DATE OF LISTING", "LISTING DATE")),
            )
        )
    if len(rows) < MINIMUM_ACCEPTED_ROWS:
        raise NseSymbolValidationError(f"only {len(rows)} valid NSE symbol rows; refusing partial master")
    return rows


def _download_csv(client: httpx.Client | None = None) -> str:
    own_client = client is None
    client = client or httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (compatible; JOVADO/1.0; security master)", "Accept": "text/csv,*/*"},
    )
    try:
        try:
            client.get("https://www.nseindia.com/market-data/securities-available-for-trading")
        except httpx.HTTPError:
            logger.info("NSE security-master warm-up unavailable")
        response = client.get(os.getenv("JOVADO_NSE_SYMBOLS_URL", DEFAULT_URL))
        response.raise_for_status()
        return response.text
    finally:
        if own_client:
            client.close()


def refresh_nse_symbols() -> dict:
    """Upsert the latest official equity listing master; never delete history."""
    try:
        rows = parse_nse_symbol_csv(_download_csv())
        fetched_at = datetime.now().astimezone()
        payload = [
            {
                "symbol": row.symbol,
                "name": row.name,
                "series": row.series,
                "listed": row.listed,
                "fetched": fetched_at,
            }
            for row in rows
        ]
        with engine.begin() as connection:
            statement = pg_insert(NseSymbol).values(payload)
            statement = statement.on_conflict_do_update(
                index_elements=["symbol"],
                set_={name: getattr(statement.excluded, name) for name in ("name", "series", "listed", "fetched")},
            )
            connection.execute(statement)
        return {
            "status": "COMPLETED",
            "provider": PROVIDER,
            "source_url": os.getenv("JOVADO_NSE_SYMBOLS_URL", DEFAULT_URL),
            "accepted_rows": len(rows),
            "fetched_at": fetched_at.isoformat(),
        }
    except Exception as exc:
        # A symbol-reference failure cannot erase a valid existing universe or
        # block cash-market refresh.  Data Health will keep it visible.
        logger.warning("NSE security-master refresh failed: %s", exc)
        return {"status": "FALLBACK_REQUIRED", "provider": PROVIDER, "reason": f"{type(exc).__name__}: {exc}"}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(refresh_nse_symbols())
