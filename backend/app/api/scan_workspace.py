"""Local-first API for scanner source records and personal trading lists.

This router intentionally does not scrape Chartink. A Chartink scan is
imported as a user-controlled snapshot and remains auditable. Formula scans
are persisted with the same shape, so every one of the user's 33 scanners can
be inspected separately before their deduplicated Combined Radar is used.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from hashlib import scrypt, sha256
from base64 import b64decode, b64encode
from hmac import compare_digest
from secrets import token_bytes, token_urlsafe
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from openpyxl import load_workbook
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models.scanner_workspace import (
    ManualWatchlistFlag,
    ManualWatchlistItem,
    PersonalFilter,
    PositionRecord,
    PositionExit,
    PositionAddition,
    Portfolio,
    PortfolioSession,
    RiskPlan,
    TradeGateReview,
    DailyJournalEntry,
    ScannerMembership,
    ScannerRun,
    StrategyMembership,
    StrategyMembershipEvent,
    WatchlistList,
    WatchlistListMember,
    TradingTrackerImport,
)
from app.db.models.prices import Price
from app.domains.research_v2.scanner_catalog import SCANNER_CATALOG, SCANNER_CATALOG_BY_ID
from app.services.scanner_formula_runner import run_user_formula_scanners
from app.services.native_scanner_runner import run_native_scanners


router = APIRouter(prefix="/api/scan-workspace", tags=["scan-workspace"])


# A reference list is verification evidence for its matching JOVADO scanner;
# it is never a second scanner result. Only unambiguous pairs are listed here.
REFERENCE_SCANNER_PAIRS = {
    "native_12_setup": "chartink_01_setup",
    "native_13_shortlist": "chartink_02_shortlist",
    "native_14_css": "chartink_03_css",
    "native_20_ipo": "chartink_04_ipo",
    "native_15_industry_strong": "chartink_05_industry_strong",
    "native_17_big_movers": "chartink_07_big_movers",
    "native_11_cup_pattern": "chartink_14_cup",
    "native_07_shoot_demand": "chartink_17_demand_zone",
    "native_10_tight_close_3w": "chartink_22_three_week_tight",
}


STRATEGY_SPECS = (
    {
        "key": "intraday",
        "label": "Intraday",
        "description": "1H context with a 15m trigger; invalidation is only a completed 15m close.",
        "invalidation_timeframe": "15m close",
    },
    {
        "key": "short_term",
        "label": "Short-term",
        "description": "Daily structure and pullback continuation; invalidation is a completed Daily close.",
        "invalidation_timeframe": "Daily close",
    },
    {
        "key": "swing",
        "label": "Swing",
        "description": "Weekly context plus Daily confirmation; invalidation is a completed Daily close.",
        "invalidation_timeframe": "Daily close",
    },
    {
        "key": "positional",
        "label": "Positional",
        "description": "Monthly/Weekly structure; invalidation is a completed Weekly close. Daily weakness is only a warning.",
        "invalidation_timeframe": "Weekly close",
    },
    {
        "key": "re_entry_watch",
        "label": "Re-entry Watch",
        "description": "Previously invalidated or extended symbols waiting for a new valid structure.",
        "invalidation_timeframe": "Depends on the originating strategy",
    },
)

MANUAL_FLAGS = (
    {"key": "priority", "label": "Priority", "color": "#fbbf24"},
    {"key": "review_today", "label": "Review today", "color": "#38bdf8"},
    {"key": "buy_zone_watch", "label": "Buy zone watch", "color": "#34d399"},
    {"key": "avoid", "label": "Avoid", "color": "#fb7185"},
    {"key": "research_more", "label": "Research more", "color": "#a78bfa"},
    {"key": "event_watch", "label": "Event watch", "color": "#fb923c"},
)

PERSONAL_FILTER_OPTIONS = {
    "universe": ["scanner_universe", "all_tracked_stocks"],
    "timeframes": ["1M", "1W", "1D", "1H", "15m"],
    "rsi": ["near_40", "near_60", "crossed_up_40", "crossed_down_60", "range_compression", "range_breakout"],
    "delivery_windows": ["5d", "10d", "15d", "20d"],
    "delivery_trend": ["rising", "stable", "falling", "mixed"],
    "structure": ["stage_1", "stage_2", "stage_3", "stage_4", "accumulation", "markup", "distribution", "markdown"],
    "context": ["monthly_support", "weekly_support", "daily_support", "hourly_support", "monthly_resistance", "weekly_resistance", "daily_resistance", "hourly_resistance", "obv_rising", "volume_expansion", "seasonality_positive", "fno_positive"],
}


class SourceSnapshotRequest(BaseModel):
    scanner_id: str
    as_of_date: date
    symbols: list[str] = Field(default_factory=list)
    metadata: dict[str, object] = Field(default_factory=dict)


class StrategyMembershipRequest(BaseModel):
    symbol: str
    strategy_key: str
    status: str = "WATCH"
    invalidation_level: float | None = None
    evidence: dict[str, object] = Field(default_factory=dict)
    reason: str = "Strategy evaluation updated"


class PersonalFilterRequest(BaseModel):
    name: str
    universe: str = "scanner_universe"
    conditions: dict[str, object] = Field(default_factory=dict)


class WatchlistItemRequest(BaseModel):
    symbol: str
    notes: str | None = None
    flags: list[str] = Field(default_factory=list)


class DeskWatchlistItemRequest(WatchlistItemRequest):
    list_id: str = "my-watchlist"
    source: str = "manual"


class WatchlistListRequest(BaseModel):
    name: str = Field(min_length=1, max_length=48)


class RiskPlanRequest(BaseModel):
    symbol: str
    direction: str = "LONG"
    sizing_mode: str = "MAX_LOSS"
    sizing_value: float = Field(gt=0)
    entry_price: float = Field(gt=0)
    stop_loss: float = Field(gt=0)
    target_price: float | None = Field(default=None, gt=0)
    instrument_type: str = "EQUITY"
    expiry_date: date | None = None
    strike_price: float | None = Field(default=None, gt=0)
    option_side: str | None = None
    lot_size: int = Field(default=1, gt=0)
    setup: str | None = Field(default=None, max_length=80)
    thesis: str | None = None
    notes: str | None = None


class PositionRecordRequest(BaseModel):
    symbol: str
    direction: str = "LONG"
    opened_on: date
    entry_price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    stop_loss: float = Field(gt=0)
    target_price: float | None = Field(default=None, gt=0)
    instrument_type: str = "EQUITY"
    expiry_date: date | None = None
    strike_price: float | None = Field(default=None, gt=0)
    option_side: str | None = None
    lot_size: int = Field(default=1, gt=0)
    setup: str | None = Field(default=None, max_length=80)
    thesis: str | None = None
    notes: str | None = None


class PositionExitRequest(BaseModel):
    exited_on: date
    quantity: int = Field(gt=0)
    exit_price: float = Field(gt=0)
    charges: float = Field(default=0, ge=0)
    exit_reason: str | None = Field(default=None, max_length=80)
    notes: str | None = None


class PositionAdditionRequest(BaseModel):
    added_on: date
    quantity: int = Field(gt=0)
    entry_price: float = Field(gt=0)
    charges: float = Field(default=0, ge=0)
    notes: str | None = None


class TradeGateReviewRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=64)
    setup: str | None = Field(default=None, max_length=80)
    decision: str = Field(min_length=1, max_length=32)
    checklist: dict = Field(default_factory=dict)
    notes: str | None = None
    reviewed_on: date


class DailyJournalRequest(BaseModel):
    entry_date: date
    notes: str = Field(min_length=1, max_length=4000)


class PortfolioCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=48)
    password: str = Field(min_length=8, max_length=256)
    initial_capital: float = Field(gt=0)


class PortfolioUnlockRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def _password_hash(password: str) -> str:
    salt = token_bytes(16)
    derived = scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${b64encode(salt).decode()}${b64encode(derived).decode()}"


def _password_matches(password: str, stored: str) -> bool:
    try:
        algorithm, n, r, p, salt, expected = stored.split("$", 6)
        if algorithm != "scrypt":
            return False
        actual = scrypt(password.encode("utf-8"), salt=b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=len(b64decode(expected)))
        return compare_digest(actual, b64decode(expected))
    except (TypeError, ValueError):
        return False


def _portfolio_session(db: Session, request: Request, portfolio_id: str) -> PortfolioSession:
    token = request.headers.get("x-jovado-portfolio-session", "").strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unlock this Portfolio first")
    session = db.scalar(select(PortfolioSession).where(PortfolioSession.token_hash == sha256(token.encode()).hexdigest(), PortfolioSession.portfolio_id == portfolio_id))
    if session is None or session.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Portfolio session has expired. Unlock it again.")
    return session


def _exit_cost_basis(row: PositionRecord, exit_row: PositionExit) -> float:
    return float(exit_row.cost_basis) if exit_row.cost_basis is not None else float(row.entry_price)


def _exit_payload(row: PositionRecord, exit_row: PositionExit) -> dict[str, object]:
    basis = _exit_cost_basis(row, exit_row)
    gross = ((float(exit_row.exit_price) - basis) if row.direction == "LONG" else (basis - float(exit_row.exit_price))) * exit_row.quantity
    charges = float(exit_row.charges or 0)
    risk_per_unit = abs(basis - float(row.stop_loss))
    realised = round(gross - charges, 2)
    return {"exit_id": exit_row.exit_id, "exited_on": exit_row.exited_on, "quantity": exit_row.quantity, "exit_price": float(exit_row.exit_price), "cost_basis": basis, "gross_pnl": round(gross, 2), "charges": charges, "exit_reason": exit_row.exit_reason, "is_final_exit": bool(exit_row.is_final_exit), "notes": exit_row.notes, "realised_pnl": realised, "r_multiple": round(realised / (risk_per_unit * exit_row.quantity), 2) if risk_per_unit else None}


def _open_position_payload(row: PositionRecord, close: dict[str, object] | None, exits: list[PositionExit], additions: list[PositionAddition]) -> dict[str, object]:
    last_close = close.get("close") if close else None
    unrealised = None
    if last_close is not None:
        unrealised = (float(last_close) - float(row.entry_price)) * row.quantity if row.direction == "LONG" else (float(row.entry_price) - float(last_close)) * row.quantity
    maximum_loss = abs(float(row.entry_price) - float(row.stop_loss)) * row.quantity
    capital_deployed = float(row.entry_price) * row.quantity
    exit_payloads = [_exit_payload(row, exit_row) for exit_row in exits]
    booked_pnl = sum(float(exit_row["realised_pnl"]) for exit_row in exit_payloads)
    return {
        "position_id": row.position_id, "symbol": row.symbol, "direction": row.direction, "opened_on": row.opened_on,
        "entry_price": float(row.entry_price), "quantity": row.quantity, "stop_loss": float(row.stop_loss), "instrument_type": row.instrument_type, "expiry_date": row.expiry_date, "strike_price": float(row.strike_price) if row.strike_price is not None else None, "option_side": row.option_side, "lot_size": row.lot_size, "setup": row.setup, "thesis": row.thesis,
        "target_price": float(row.target_price) if row.target_price is not None else None, "notes": row.notes,
        "last_close": last_close, "last_close_as_of": close.get("as_of") if close else None,
        "unrealised_pnl": unrealised, "maximum_loss": maximum_loss, "capital_deployed": capital_deployed,
        "booked_pnl": round(booked_pnl, 2),
        "total_sold_quantity": sum(exit_row.quantity for exit_row in exits),
        "average_exit_price": round(sum(float(exit_row.exit_price) * exit_row.quantity for exit_row in exits) / sum(exit_row.quantity for exit_row in exits), 2) if exits else None,
        "additions": [{"addition_id": addition.addition_id, "added_on": addition.added_on, "quantity": addition.quantity, "entry_price": float(addition.entry_price), "charges": float(addition.charges or 0), "notes": addition.notes} for addition in additions],
        "exits": exit_payloads,
    }


def _catalog_item(scanner_id: str):
    item = SCANNER_CATALOG_BY_ID.get(scanner_id)
    if not item:
        raise HTTPException(status_code=404, detail="Unknown scanner id")
    return item


def _normalise_symbols(symbols: list[str]) -> list[str]:
    return sorted({symbol.strip().upper() for symbol in symbols if symbol and symbol.strip()})


def _latest_runs(db: Session) -> dict[str, ScannerRun]:
    latest: dict[str, ScannerRun] = {}
    rows = db.scalars(select(ScannerRun).order_by(desc(ScannerRun.imported_at))).all()
    for row in rows:
        latest.setdefault(row.scanner_id, row)
    return latest


def _strategy_response(row: StrategyMembership) -> dict[str, object]:
    return {
        "membership_id": row.membership_id,
        "symbol": row.symbol,
        "strategy_key": row.strategy_key,
        "status": row.status,
        "invalidation_timeframe": row.invalidation_timeframe,
        "invalidation_level": float(row.invalidation_level) if row.invalidation_level is not None else None,
        "evidence": row.evidence,
        "entered_at": row.entered_at,
        "updated_at": row.updated_at,
    }


def _quote_snapshots(db: Session, symbols: list[str], as_of_date: date) -> dict[str, dict[str, object]]:
    """Return the run-date OHLCV and prior close without changing scan membership.

    Scanner membership is immutable source data.  These values are only a
    read-only display companion for the results table, tied to the same
    completed daily candle used by the run wherever that candle exists.
    """
    if not symbols:
        return {}

    rows = db.scalars(
        select(Price)
        .where(Price.symbol.in_(symbols), Price.date <= as_of_date)
        .order_by(Price.symbol, desc(Price.date))
    ).all()
    latest: dict[str, Price] = {}
    previous: dict[str, Price] = {}
    for row in rows:
        if row.symbol not in latest:
            latest[row.symbol] = row
        elif row.symbol not in previous:
            previous[row.symbol] = row

    snapshots: dict[str, dict[str, object]] = {}
    for symbol, row in latest.items():
        prev_close = previous.get(symbol).close if symbol in previous else None
        close = float(row.close) if row.close is not None else None
        previous_close = float(prev_close) if prev_close is not None else None
        snapshots[symbol] = {
            "as_of_date": row.date,
            "open": float(row.open) if row.open is not None else None,
            "high": float(row.high) if row.high is not None else None,
            "low": float(row.low) if row.low is not None else None,
            "close": close,
            "previous_close": previous_close,
            "change_pct": round((close - previous_close) / previous_close * 100, 2) if close is not None and previous_close not in (None, 0) else None,
            "volume": int(row.volume) if row.volume is not None else None,
        }
    return snapshots


@router.get("/catalog")
def scanner_catalog(db: Session = Depends(get_db)):
    latest = _latest_runs(db)
    return {
        "total_scanners": len(SCANNER_CATALOG),
        "native_scanners": sum(item.source_type == "native_engine" for item in SCANNER_CATALOG),
        "source_scanners": sum(item.source_type == "chartink_snapshot" for item in SCANNER_CATALOG),
        "formula_scanners": sum(item.source_type == "user_formula" for item in SCANNER_CATALOG),
        "scanners": [
            {
                **item.to_dict(),
                "latest_run": (
                    {
                        "as_of_date": latest[item.scanner_id].as_of_date,
                        "status": latest[item.scanner_id].status,
                        "source_count": latest[item.scanner_id].source_count,
                        "data_required_count": (
                            int((latest[item.scanner_id].metadata_json.get("result_counts") or {}).get("DATA_REQUIRED", 0))
                            if isinstance(latest[item.scanner_id].metadata_json, dict)
                            else 0
                        ),
                        "coverage": (
                            str(latest[item.scanner_id].metadata_json.get("coverage", "UNKNOWN"))
                            if isinstance(latest[item.scanner_id].metadata_json, dict)
                            else "UNKNOWN"
                        ),
                        "missing_requirements": (
                            list(latest[item.scanner_id].metadata_json.get("missing_requirements") or [])
                            if isinstance(latest[item.scanner_id].metadata_json, dict)
                            else []
                        ),
                        "imported_at": latest[item.scanner_id].imported_at,
                    }
                    if item.scanner_id in latest
                    else None
                ),
            }
            for item in SCANNER_CATALOG
        ],
    }


@router.get("/scanners/{scanner_id}/results")
def scanner_results(scanner_id: str, db: Session = Depends(get_db)):
    item = _catalog_item(scanner_id)
    run = _latest_runs(db).get(scanner_id)
    if run is None:
        message = "No saved output yet."
        if item.source_type == "native_engine":
            message = "Run all local scanners to evaluate this TradON engine."
        elif item.source_type == "user_formula":
            message = "Run all local scanners to evaluate this formula after its data requirements are available."
        else:
            message = "Save an imported source snapshot to see this raw source output."
        return {"scanner": item.to_dict(), "run": None, "memberships": [], "message": message}
    memberships = db.scalars(
        select(ScannerMembership).where(ScannerMembership.run_id == run.run_id).order_by(ScannerMembership.symbol)
    ).all()
    quotes = _quote_snapshots(db, [row.symbol for row in memberships], run.as_of_date)
    return {
        "scanner": item.to_dict(),
        "run": {"run_id": run.run_id, "as_of_date": run.as_of_date, "status": run.status, "source_count": run.source_count, "imported_at": run.imported_at, "metadata": run.metadata_json},
        "memberships": [
            {"symbol": row.symbol, "status": row.result_status, "evidence": row.evidence, "quote": quotes.get(row.symbol)}
            for row in memberships
        ],
    }


@router.get("/scanners/{scanner_id}/validation")
def scanner_validation(scanner_id: str, db: Session = Depends(get_db)):
    """Compare a calculated scanner run with its saved Chartink reference.

    The comparison is read-only. It makes missing and extra symbols visible
    without ever overwriting either the formula output or the source list.
    """
    calculated_id = scanner_id
    reference_id = REFERENCE_SCANNER_PAIRS.get(scanner_id)
    if reference_id is None:
        reverse = {reference: calculated for calculated, reference in REFERENCE_SCANNER_PAIRS.items()}
        calculated_id = reverse.get(scanner_id, scanner_id)
        reference_id = REFERENCE_SCANNER_PAIRS.get(calculated_id)
    if reference_id is None:
        return {"available": False, "message": "No linked reference list is configured for this scanner."}

    latest = _latest_runs(db)
    calculated_run = latest.get(calculated_id)
    reference_run = latest.get(reference_id)
    if calculated_run is None or reference_run is None:
        return {
            "available": True,
            "ready": False,
            "message": "Run the TradON scanner and save its reference list for the same date to compare them.",
        }
    if calculated_run.as_of_date != reference_run.as_of_date:
        return {
            "available": True,
            "ready": False,
            "calculated_date": calculated_run.as_of_date,
            "reference_date": reference_run.as_of_date,
            "message": "The calculated run and reference list have different dates. Save or run the same completed day before comparing them.",
        }

    calculated = set(db.scalars(select(ScannerMembership.symbol).where(ScannerMembership.run_id == calculated_run.run_id)).all())
    reference = set(db.scalars(select(ScannerMembership.symbol).where(ScannerMembership.run_id == reference_run.run_id)).all())
    return {
        "available": True,
        "ready": True,
        "calculated_scanner_id": calculated_id,
        "reference_scanner_id": reference_id,
        "calculated_date": calculated_run.as_of_date,
        "reference_date": reference_run.as_of_date,
        "calculated_count": len(calculated),
        "reference_count": len(reference),
        "matched": sorted(calculated & reference),
        "missing": sorted(reference - calculated),
        "extra": sorted(calculated - reference),
    }


@router.post("/source-snapshots", status_code=status.HTTP_201_CREATED)
def import_source_snapshot(payload: SourceSnapshotRequest, db: Session = Depends(get_db)):
    item = _catalog_item(payload.scanner_id)
    if item.source_type != "chartink_snapshot":
        raise HTTPException(status_code=422, detail="Only imported-source scanners accept a pasted snapshot")
    symbols = _normalise_symbols(payload.symbols)
    existing = db.scalar(
        select(ScannerRun).where(
            ScannerRun.scanner_id == item.scanner_id,
            ScannerRun.as_of_date == payload.as_of_date,
            ScannerRun.run_kind == item.source_type,
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="A source snapshot for this scanner and date is already saved. Keep it immutable; import a new date for a new scan.")
    checksum = sha256("\n".join(symbols).encode()).hexdigest()
    run = ScannerRun(
        run_id=str(uuid4()),
        scanner_id=item.scanner_id,
        as_of_date=payload.as_of_date,
        run_kind=item.source_type,
        status="IMPORTED",
        source_count=len(symbols),
        checksum=checksum,
        source_url=item.source_url,
        metadata_json={**payload.metadata, "integrity": "source_membership_preserved"},
    )
    db.add(run)
    for symbol in symbols:
        db.add(ScannerMembership(
            membership_id=str(uuid4()), run_id=run.run_id, scanner_id=item.scanner_id,
            as_of_date=payload.as_of_date, symbol=symbol, result_status="MATCH", evidence={"source": item.source_type},
        ))
    db.commit()
    return {"run_id": run.run_id, "scanner_id": item.scanner_id, "as_of_date": payload.as_of_date, "source_count": len(symbols), "checksum": checksum}


@router.post("/formula-runs")
def run_formula_scanners():
    """Run every supplied formula against the latest completed canonical data."""
    return run_user_formula_scanners()


@router.post("/scanners/{scanner_id}/run")
def run_one_scanner(scanner_id: str):
    """Run exactly the selected calculated scanner, never a reference list."""
    item = _catalog_item(scanner_id)
    try:
        if item.source_type == "native_engine":
            return run_native_scanners(scanner_ids=(scanner_id,))
        if item.source_type == "user_formula":
            return run_user_formula_scanners(scanner_ids=(scanner_id,))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"{item.label} could not run: {type(exc).__name__}: {exc}") from exc
    raise HTTPException(
        status_code=422,
        detail="Reference lists are validation evidence. Save a pasted list instead of running this source.",
    )


@router.post("/run-all-local")
def run_all_local_scanners():
    """Manually run local scanners without fetching or scraping external data."""
    try:
        native = run_native_scanners()
    except Exception as exc:
        # The workspace must always return an actionable status instead of an
        # unhandled 500 if one local dependency is temporarily unavailable.
        native = {"status": "FAILED", "reason": f"{type(exc).__name__}: {exc}"}
    try:
        formulas = run_user_formula_scanners()
    except Exception as exc:
        formulas = {"status": "FAILED", "reason": f"{type(exc).__name__}: {exc}"}
    return {
        "status": "COMPLETE" if native.get("status") == "COMPLETE" and formulas.get("status") == "COMPLETE" else "PARTIAL",
        "native": native,
        "formulas": formulas,
    }


@router.get("/combined-radar")
def combined_radar(db: Session = Depends(get_db)):
    latest = _latest_runs(db)
    # Reference lists are evidence only. A combined calculated radar must not
    # silently mix Chartink snapshots with JOVADO's computed output.
    run_ids = [
        run.run_id
        for scanner_id, run in latest.items()
        if SCANNER_CATALOG_BY_ID.get(scanner_id)
        and SCANNER_CATALOG_BY_ID[scanner_id].source_type != "chartink_snapshot"
    ]
    if not run_ids:
        return {"symbols": [], "source_scanner_count": 0, "message": "No scanner outputs are saved yet."}
    rows = db.scalars(select(ScannerMembership).where(ScannerMembership.run_id.in_(run_ids), ScannerMembership.result_status == "MATCH")).all()
    by_symbol: dict[str, list[str]] = {}
    for row in rows:
        by_symbol.setdefault(row.symbol, []).append(row.scanner_id)
    return {
        "source_scanner_count": len(run_ids),
        "symbols": [{"symbol": symbol, "source_scanners": sorted(source_ids), "source_count": len(source_ids)} for symbol, source_ids in sorted(by_symbol.items())],
        "integrity": "Combined Radar is a deduplicated view; raw scanner membership remains unchanged.",
    }


@router.get("/strategies")
def strategy_lists(db: Session = Depends(get_db)):
    rows = db.scalars(select(StrategyMembership).order_by(StrategyMembership.strategy_key, StrategyMembership.symbol)).all()
    grouped = {item["key"]: [] for item in STRATEGY_SPECS}
    for row in rows:
        grouped.setdefault(row.strategy_key, []).append(_strategy_response(row))
    return {"strategies": [{**spec, "memberships": grouped.get(spec["key"], [])} for spec in STRATEGY_SPECS]}


@router.post("/strategies/memberships")
def upsert_strategy_membership(payload: StrategyMembershipRequest, db: Session = Depends(get_db)):
    spec = next((item for item in STRATEGY_SPECS if item["key"] == payload.strategy_key), None)
    if not spec:
        raise HTTPException(status_code=422, detail="Unknown strategy key")
    symbol = payload.symbol.strip().upper()
    row = db.scalar(select(StrategyMembership).where(StrategyMembership.symbol == symbol, StrategyMembership.strategy_key == payload.strategy_key))
    previous_status = row.status if row else None
    now = datetime.now(timezone.utc)
    if row is None:
        row = StrategyMembership(
            membership_id=str(uuid4()), symbol=symbol, strategy_key=payload.strategy_key, status=payload.status,
            invalidation_timeframe=spec["invalidation_timeframe"], invalidation_level=payload.invalidation_level,
            evidence=payload.evidence, entered_at=now, updated_at=now,
        )
        db.add(row)
    else:
        row.status = payload.status
        row.invalidation_level = payload.invalidation_level
        row.evidence = payload.evidence
        row.updated_at = now
    db.add(StrategyMembershipEvent(
        event_id=str(uuid4()), membership_id=row.membership_id, symbol=symbol, strategy_key=payload.strategy_key,
        previous_status=previous_status, current_status=payload.status, reason=payload.reason, payload=payload.evidence, occurred_at=now,
    ))
    db.commit()
    db.refresh(row)
    return _strategy_response(row)


@router.get("/strategies/history")
def strategy_history(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(StrategyMembershipEvent).where(StrategyMembershipEvent.current_status.in_(["INVALIDATED", "RE_ENTRY_WATCH"])).order_by(desc(StrategyMembershipEvent.occurred_at))
    ).all()
    return {"events": [{"event_id": row.event_id, "symbol": row.symbol, "strategy_key": row.strategy_key, "previous_status": row.previous_status, "current_status": row.current_status, "reason": row.reason, "payload": row.payload, "occurred_at": row.occurred_at} for row in rows]}


@router.get("/personal-filter/options")
def personal_filter_options():
    return {"options": PERSONAL_FILTER_OPTIONS, "default": {"universe": "scanner_universe", "conditions": {}}, "note": "No conditions are selected by default. A personal filter never changes source scanner or strategy-list membership."}


@router.get("/personal-filters")
def list_personal_filters(db: Session = Depends(get_db)):
    rows = db.scalars(select(PersonalFilter).order_by(desc(PersonalFilter.updated_at))).all()
    return {"filters": [{"filter_id": row.filter_id, "name": row.name, "universe": row.universe, "conditions": row.conditions, "created_at": row.created_at, "updated_at": row.updated_at} for row in rows]}


@router.post("/personal-filters", status_code=status.HTTP_201_CREATED)
def create_personal_filter(payload: PersonalFilterRequest, db: Session = Depends(get_db)):
    if payload.universe not in PERSONAL_FILTER_OPTIONS["universe"]:
        raise HTTPException(status_code=422, detail="Unknown personal-filter universe")
    now = datetime.now(timezone.utc)
    row = PersonalFilter(filter_id=str(uuid4()), name=payload.name.strip() or "Untitled filter", universe=payload.universe, conditions=payload.conditions, created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    return {"filter_id": row.filter_id, "name": row.name, "universe": row.universe, "conditions": row.conditions}


@router.get("/watchlist")
def get_watchlist(db: Session = Depends(get_db)):
    rows = db.scalars(select(ManualWatchlistItem).order_by(ManualWatchlistItem.symbol)).all()
    flags = db.scalars(select(ManualWatchlistFlag)).all()
    by_symbol: dict[str, list[dict[str, str]]] = {}
    for flag in flags:
        by_symbol.setdefault(flag.symbol, []).append({"key": flag.flag_key, "label": flag.label, "color": flag.color})
    return {"items": [{"symbol": row.symbol, "notes": row.notes, "flags": by_symbol.get(row.symbol, []), "created_at": row.created_at, "updated_at": row.updated_at} for row in rows], "available_flags": MANUAL_FLAGS}


@router.post("/watchlist")
def upsert_watchlist_item(payload: WatchlistItemRequest, db: Session = Depends(get_db)):
    symbol = payload.symbol.strip().upper()
    if not symbol:
        raise HTTPException(status_code=422, detail="Symbol is required")
    allowed = {item["key"]: item for item in MANUAL_FLAGS}
    unknown = sorted(set(payload.flags) - set(allowed))
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown flag: {', '.join(unknown)}")
    row = db.get(ManualWatchlistItem, symbol)
    now = datetime.now(timezone.utc)
    if row is None:
        row = ManualWatchlistItem(symbol=symbol, notes=payload.notes, created_at=now, updated_at=now)
        db.add(row)
        # Flags reference the saved symbol through a foreign key.  Flush the
        # parent row first so a first-time save with categories is valid.
        db.flush()
    else:
        row.notes = payload.notes
        row.updated_at = now
    existing = {flag.flag_key: flag for flag in db.scalars(select(ManualWatchlistFlag).where(ManualWatchlistFlag.symbol == symbol)).all()}
    for key, flag in existing.items():
        if key not in payload.flags:
            db.delete(flag)
    for key in payload.flags:
        if key not in existing:
            spec = allowed[key]
            db.add(ManualWatchlistFlag(flag_id=str(uuid4()), symbol=symbol, flag_key=key, label=spec["label"], color=spec["color"]))
    db.commit()
    return {"symbol": symbol, "notes": payload.notes, "flags": payload.flags}


@router.delete("/watchlist/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
def remove_watchlist_item(symbol: str, db: Session = Depends(get_db)):
    row = db.get(ManualWatchlistItem, symbol.strip().upper())
    if row:
        db.delete(row)
        db.commit()


def _desk_flags(db: Session) -> dict[str, list[dict[str, str]]]:
    flags = db.scalars(select(ManualWatchlistFlag)).all()
    by_symbol: dict[str, list[dict[str, str]]] = {}
    for flag in flags:
        by_symbol.setdefault(flag.symbol, []).append({"key": flag.flag_key, "label": flag.label, "color": flag.color})
    return by_symbol


def _desk_closes(db: Session, symbols: list[str]) -> dict[str, dict[str, object]]:
    if not symbols:
        return {}
    rows = db.scalars(select(Price).where(Price.symbol.in_(symbols)).order_by(Price.date.desc())).all()
    latest: dict[str, dict[str, object]] = {}
    for row in rows:
        if row.symbol not in latest:
            latest[row.symbol] = {"close": float(row.close) if row.close is not None else None, "as_of": row.date}
    return latest


def _tracker_sheet(workbook, token: str):
    return next((sheet for sheet in workbook.worksheets if token in sheet.title.casefold()), None)


def _tracker_value(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return round(value, 8)
    return value


def _tracker_number(value) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _tracker_rows(sheet, header_name: str = "Symbol") -> list[dict[str, object]]:
    """Read populated tracker rows below a named header, never blank formula rows."""
    if sheet is None:
        return []
    header_row = None
    headers: list[str] = []
    for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        cleaned = [str(value).replace("\n", " ").strip() if value is not None else "" for value in row]
        if header_name in cleaned:
            header_row = row_index
            headers = cleaned
            break
    if header_row is None:
        return []
    records: list[dict[str, object]] = []
    for row in sheet.iter_rows(min_row=header_row + 1, values_only=True):
        values = [_tracker_value(value) for value in row]
        record = {headers[index]: values[index] for index in range(min(len(headers), len(values))) if headers[index]}
        if record.get(header_name) not in (None, ""):
            records.append(record)
    return records


def _tracker_value_by_label(sheet, label: str):
    if sheet is None:
        return None
    for row in sheet.iter_rows(values_only=True):
        if row and str(row[0]).strip() == label:
            return _tracker_value(row[1] if len(row) > 1 else None)
    return None


def _tracker_dashboard(journal: list[dict[str, object]]) -> dict[str, object]:
    pnl = [_tracker_number(row.get("Net P&L (₹)")) for row in journal]
    pnl = [value for value in pnl if value is not None]
    wins = [value for value in pnl if value > 0]
    losses = [value for value in pnl if value < 0]
    gross_loss = abs(sum(losses))
    return {
        "total_trades": len(pnl),
        "win_rate": round(len(wins) / len(pnl) * 100, 2) if pnl else None,
        "net_pnl": round(sum(pnl), 2),
        "average_win": round(sum(wins) / len(wins), 2) if wins else None,
        "average_loss": round(sum(losses) / len(losses), 2) if losses else None,
        "profit_factor": round(sum(wins) / gross_loss, 2) if gross_loss else None,
    }


def _parse_trading_tracker_snapshot(payload: bytes) -> dict[str, object]:
    try:
        workbook = load_workbook(BytesIO(payload), data_only=True, read_only=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Choose a valid .xlsx Trading Tracker file.") from exc

    positions = _tracker_rows(_tracker_sheet(workbook, "position tracker"))
    partial_exits = _tracker_rows(_tracker_sheet(workbook, "partial exits"))
    journal = _tracker_rows(_tracker_sheet(workbook, "trade journal"))
    watchlist = _tracker_rows(_tracker_sheet(workbook, "watchlist"))
    risk_sheet = _tracker_sheet(workbook, "risk management")
    charges_sheet = _tracker_sheet(workbook, "charges calculator")
    capital = _tracker_number(_tracker_value_by_label(risk_sheet, "Total Capital (₹)"))
    risk_pct = _tracker_number(_tracker_value_by_label(risk_sheet, "Max Risk per Trade (%)"))
    daily_loss_pct = _tracker_number(_tracker_value_by_label(risk_sheet, "Max Daily Loss Limit (%)"))
    return {
        "positions": positions,
        "partial_exits": partial_exits,
        "trade_journal": journal,
        "watchlist": watchlist,
        "risk_settings": {
            "capital": capital,
            "max_risk_per_trade_pct": risk_pct,
            "max_loss_per_trade": round(capital * risk_pct / 100, 2) if capital is not None and risk_pct is not None else None,
            "max_daily_loss_pct": daily_loss_pct,
            "max_daily_loss": round(capital * daily_loss_pct / 100, 2) if capital is not None and daily_loss_pct is not None else None,
            "max_open_positions": _tracker_value_by_label(risk_sheet, "Max Open Positions"),
            "max_sector_concentration_pct": _tracker_value_by_label(risk_sheet, "Max Sector Concentration (%)"),
        },
        "charges": {
            "buy_price": _tracker_value_by_label(charges_sheet, "Buy Price (₹)"),
            "sell_price": _tracker_value_by_label(charges_sheet, "Sell Price (₹)"),
            "quantity": _tracker_value_by_label(charges_sheet, "Quantity"),
            "segment": _tracker_value_by_label(charges_sheet, "Segment"),
            "brokerage_per_trade": _tracker_value_by_label(charges_sheet, "Brokerage/Trade"),
            "total_charges": _tracker_value_by_label(charges_sheet, "TOTAL CHARGES"),
            "net_pnl": _tracker_value_by_label(charges_sheet, "Net P&L (after charges)"),
            "break_even_price": _tracker_value_by_label(charges_sheet, "Break-even Price (₹)"),
        },
        "performance": _tracker_dashboard(journal),
        "warnings": [
            "Imported values are a saved Excel snapshot. TradON does not alter the original workbook.",
            "Performance is recalculated from completed Trade Journal rows only, not blank formula rows.",
            "Risk percentages are treated as percentages: 1 means 1%, not 100%.",
        ],
    }


def _risk_plan_values(payload: RiskPlanRequest) -> tuple[str, str, int, float, float | None, float, float]:
    direction = payload.direction.strip().upper()
    if direction not in {"LONG", "SHORT"}:
        raise HTTPException(status_code=422, detail="Direction must be LONG or SHORT")
    risk_per_share = abs(payload.entry_price - payload.stop_loss)
    if risk_per_share == 0:
        raise HTTPException(status_code=422, detail="Entry and stop loss must be different")
    if direction == "LONG" and payload.stop_loss >= payload.entry_price:
        raise HTTPException(status_code=422, detail="For a long plan, stop loss must be below entry")
    if direction == "SHORT" and payload.stop_loss <= payload.entry_price:
        raise HTTPException(status_code=422, detail="For a short plan, stop loss must be above entry")
    if payload.target_price is not None and ((direction == "LONG" and payload.target_price <= payload.entry_price) or (direction == "SHORT" and payload.target_price >= payload.entry_price)):
        raise HTTPException(status_code=422, detail="Target must be on the reward side of entry")
    sizing_mode = payload.sizing_mode.strip().upper()
    if sizing_mode not in {"QUANTITY", "FIXED_CAPITAL", "MAX_LOSS"}:
        raise HTTPException(status_code=422, detail="Sizing mode must be QUANTITY, FIXED_CAPITAL or MAX_LOSS")
    if sizing_mode == "QUANTITY":
        quantity = int(payload.sizing_value)
    elif sizing_mode == "FIXED_CAPITAL":
        quantity = int(payload.sizing_value // payload.entry_price)
    else:
        quantity = int(payload.sizing_value // risk_per_share)
    if quantity < 1:
        raise HTTPException(status_code=422, detail="The selected sizing value does not cover one unit at this entry and stop")
    reward_risk = abs(payload.target_price - payload.entry_price) / risk_per_share if payload.target_price is not None else None
    capital_required = quantity * payload.entry_price
    maximum_loss = quantity * risk_per_share
    return direction, sizing_mode, quantity, risk_per_share, reward_risk, capital_required, maximum_loss


def _instrument_fields(instrument_type: str, expiry_date: date | None, strike_price: float | None, option_side: str | None, lot_size: int) -> tuple[str, date | None, float | None, str | None, int]:
    kind = instrument_type.strip().upper()
    allowed = {"EQUITY", "INDEX", "FUTURE", "STOCK_OPTION", "INDEX_OPTION", "OTHER"}
    if kind not in allowed:
        raise HTTPException(status_code=422, detail="Choose a valid instrument type")
    side = option_side.strip().upper() if option_side else None
    if kind in {"STOCK_OPTION", "INDEX_OPTION"}:
        if expiry_date is None or strike_price is None or side not in {"CALL", "PUT"}:
            raise HTTPException(status_code=422, detail="Options need expiry, strike price and Call or Put")
    elif side is not None:
        raise HTTPException(status_code=422, detail="Call or Put applies only to options")
    return kind, expiry_date, strike_price, side, lot_size


@router.get("/portfolios")
def list_portfolios(db: Session = Depends(get_db)):
    """List only safe profile metadata; never return account data while locked."""
    rows = db.scalars(select(Portfolio).order_by(Portfolio.created_at)).all()
    return {"portfolios": [{"portfolio_id": row.portfolio_id, "name": row.name, "created_at": row.created_at} for row in rows]}


@router.post("/portfolios", status_code=status.HTTP_201_CREATED)
def create_portfolio(payload: PortfolioCreateRequest, db: Session = Depends(get_db)):
    name = " ".join(payload.name.split())
    if not name:
        raise HTTPException(status_code=422, detail="Portfolio name is required")
    if db.scalar(select(Portfolio).where(func.lower(Portfolio.name) == name.lower())) is not None:
        raise HTTPException(status_code=409, detail="A Portfolio with this name already exists")
    row = Portfolio(portfolio_id=str(uuid4()), name=name, password_hash=_password_hash(payload.password), initial_capital=payload.initial_capital)
    db.add(row)
    db.flush()
    token = token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=8)
    db.add(PortfolioSession(session_id=str(uuid4()), portfolio_id=row.portfolio_id, token_hash=sha256(token.encode()).hexdigest(), expires_at=expires_at))
    db.commit()
    return {"portfolio": {"portfolio_id": row.portfolio_id, "name": row.name, "created_at": row.created_at}, "session_token": token, "expires_at": expires_at}


@router.post("/portfolios/{portfolio_id}/unlock")
def unlock_portfolio(portfolio_id: str, payload: PortfolioUnlockRequest, db: Session = Depends(get_db)):
    row = db.get(Portfolio, portfolio_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    if not _password_matches(payload.password, row.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect Portfolio password")
    token = token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=8)
    db.add(PortfolioSession(session_id=str(uuid4()), portfolio_id=row.portfolio_id, token_hash=sha256(token.encode()).hexdigest(), expires_at=expires_at))
    db.commit()
    return {"portfolio": {"portfolio_id": row.portfolio_id, "name": row.name}, "session_token": token, "expires_at": expires_at}


@router.get("/portfolios/{portfolio_id}/overview")
def portfolio_overview(portfolio_id: str, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    portfolio_rows = db.scalars(select(PositionRecord).where(PositionRecord.portfolio_id == portfolio_id).order_by(desc(PositionRecord.opened_on))).all()
    rows = [row for row in portfolio_rows if row.status == "OPEN"]
    closes = _desk_closes(db, [row.symbol for row in rows])
    exit_rows = db.scalars(select(PositionExit).where(PositionExit.position_id.in_([row.position_id for row in portfolio_rows])).order_by(desc(PositionExit.exited_on), desc(PositionExit.created_at))).all() if portfolio_rows else []
    addition_rows = db.scalars(select(PositionAddition).where(PositionAddition.position_id.in_([row.position_id for row in portfolio_rows])).order_by(desc(PositionAddition.added_on), desc(PositionAddition.created_at))).all() if portfolio_rows else []
    exits_by_position: dict[str, list[PositionExit]] = {}
    for exit_row in exit_rows:
        exits_by_position.setdefault(exit_row.position_id, []).append(exit_row)
    additions_by_position: dict[str, list[PositionAddition]] = {}
    for addition_row in addition_rows:
        additions_by_position.setdefault(addition_row.position_id, []).append(addition_row)
    positions = [_open_position_payload(row, closes.get(row.symbol), exits_by_position.get(row.position_id, []), additions_by_position.get(row.position_id, [])) for row in rows]
    deployed = round(sum(float(row["capital_deployed"]) for row in positions), 2)
    open_risk = round(sum(float(row["maximum_loss"]) for row in positions), 2)
    open_pnl = round(sum(float(row["unrealised_pnl"] or 0) for row in positions), 2)
    position_by_id = {row.position_id: row for row in portfolio_rows}
    booked_pnl = round(sum(float(_exit_payload(position_by_id[exit_row.position_id], exit_row)["realised_pnl"]) for exit_row in exit_rows), 2)
    capital = float(portfolio.initial_capital)
    return {
        "portfolio": {"portfolio_id": portfolio.portfolio_id, "name": portfolio.name, "initial_capital": capital},
        # Remaining deployment is held at its entry cost.  Realised profit or
        # loss is cash again, so it belongs in free cash rather than being
        # silently lost when a user records a partial exit.
        "summary": {"capital": capital, "deployed": deployed, "free_cash": round(capital - deployed + booked_pnl, 2), "open_risk": open_risk, "open_pnl": open_pnl, "booked_pnl": booked_pnl, "position_count": len(positions)},
        "positions": positions,
    }


class PortfolioTelegramConsentRequest(BaseModel):
    enabled: bool
    recipient_id: str | None = None


@router.get('/portfolios/{portfolio_id}/telegram-sharing')
def get_portfolio_telegram_sharing(portfolio_id: str, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db,request,portfolio_id)
    from app.services.telegram_portfolio_review import portfolio_consent
    return portfolio_consent(db,portfolio_id)


@router.put('/portfolios/{portfolio_id}/telegram-sharing')
def save_portfolio_telegram_sharing(portfolio_id: str, payload: PortfolioTelegramConsentRequest, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db,request,portfolio_id)
    from app.services.telegram_portfolio_review import portfolio_consent
    try:
        return portfolio_consent(db,portfolio_id,recipient_id=payload.recipient_id,enabled=payload.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc


@router.post("/portfolios/{portfolio_id}/positions", status_code=status.HTTP_201_CREATED)
def create_portfolio_position(portfolio_id: str, payload: PositionRecordRequest, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    if db.get(Portfolio, portfolio_id) is None:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    direction = payload.direction.strip().upper()
    if direction not in {"LONG", "SHORT"}:
        raise HTTPException(status_code=422, detail="Direction must be LONG or SHORT")
    instrument_type, expiry_date, strike_price, option_side, lot_size = _instrument_fields(payload.instrument_type, payload.expiry_date, payload.strike_price, payload.option_side, payload.lot_size)
    row = PositionRecord(position_id=str(uuid4()), portfolio_id=portfolio_id, symbol=payload.symbol.strip().upper(), direction=direction, opened_on=payload.opened_on, entry_price=payload.entry_price, quantity=payload.quantity, stop_loss=payload.stop_loss, target_price=payload.target_price, instrument_type=instrument_type, expiry_date=expiry_date, strike_price=strike_price, option_side=option_side, lot_size=lot_size, setup=payload.setup.strip() if payload.setup else None, thesis=payload.thesis.strip() if payload.thesis else None, notes=payload.notes)
    db.add(row)
    db.commit()
    return {"position_id": row.position_id, "symbol": row.symbol, "portfolio_id": portfolio_id}


@router.post("/portfolios/{portfolio_id}/positions/{position_id}/partial-exits", status_code=status.HTTP_201_CREATED)
def record_partial_exit(portfolio_id: str, position_id: str, payload: PositionExitRequest, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    position = db.scalar(select(PositionRecord).where(PositionRecord.position_id == position_id, PositionRecord.portfolio_id == portfolio_id, PositionRecord.status == "OPEN").with_for_update())
    if position is None:
        raise HTTPException(status_code=404, detail="Open Portfolio position not found")
    if payload.quantity > position.quantity:
        raise HTTPException(status_code=422, detail=f"Only {position.quantity} shares remain in this position")
    is_final_exit = payload.quantity == position.quantity
    exit_row = PositionExit(exit_id=str(uuid4()), position_id=position.position_id, exited_on=payload.exited_on, quantity=payload.quantity, exit_price=payload.exit_price, cost_basis=position.entry_price, charges=payload.charges, exit_reason=payload.exit_reason.strip() if payload.exit_reason else None, is_final_exit=is_final_exit, notes=payload.notes)
    position.quantity -= payload.quantity
    if position.quantity == 0:
        position.status = "CLOSED"
    db.add(exit_row)
    db.commit()
    gross = ((payload.exit_price - float(position.entry_price)) if position.direction == "LONG" else (float(position.entry_price) - payload.exit_price)) * payload.quantity
    return {"exit_id": exit_row.exit_id, "position_id": position.position_id, "remaining_quantity": position.quantity, "status": position.status, "gross_pnl": round(gross, 2), "charges": payload.charges, "realised_pnl": round(gross - payload.charges, 2)}


@router.post("/portfolios/{portfolio_id}/positions/{position_id}/additions", status_code=status.HTTP_201_CREATED)
def record_position_addition(portfolio_id: str, position_id: str, payload: PositionAdditionRequest, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    position = db.scalar(select(PositionRecord).where(PositionRecord.position_id == position_id, PositionRecord.portfolio_id == portfolio_id, PositionRecord.status == "OPEN").with_for_update())
    if position is None:
        raise HTTPException(status_code=404, detail="Open Portfolio position not found")
    prior_quantity = position.quantity
    signed_charges = payload.charges if position.direction == "LONG" else -payload.charges
    prior_basis = float(position.entry_price) * prior_quantity
    added_basis = payload.entry_price * payload.quantity + signed_charges
    position.entry_price = (prior_basis + added_basis) / (prior_quantity + payload.quantity)
    position.quantity += payload.quantity
    addition = PositionAddition(addition_id=str(uuid4()), position_id=position.position_id, added_on=payload.added_on, quantity=payload.quantity, entry_price=payload.entry_price, charges=payload.charges, notes=payload.notes)
    db.add(addition)
    db.commit()
    return {"addition_id": addition.addition_id, "position_id": position.position_id, "quantity": position.quantity, "average_entry_price": round(float(position.entry_price), 4)}


def _rsi_14(closes: list[float]) -> float | None:
    if len(closes) < 15:
        return None
    gains = [max(closes[index] - closes[index - 1], 0) for index in range(1, 15)]
    losses = [max(closes[index - 1] - closes[index], 0) for index in range(1, 15)]
    average_gain, average_loss = sum(gains) / 14, sum(losses) / 14
    if average_loss == 0:
        return 100.0
    relative_strength = average_gain / average_loss
    return round(100 - (100 / (1 + relative_strength)), 2)


def _auto_trade_gate(db: Session, symbol: str) -> dict[str, object]:
    candles = list(reversed(db.scalars(select(Price).where(Price.symbol == symbol).order_by(desc(Price.date)).limit(60)).all()))
    closes = [float(candle.close) for candle in candles if candle.close is not None]
    volumes = [float(candle.volume) for candle in candles if candle.volume is not None]
    latest = candles[-1] if candles else None
    sma20 = sum(closes[-20:]) / 20 if len(closes) >= 20 else None
    sma50 = sum(closes[-50:]) / 50 if len(closes) >= 50 else None
    rsi = _rsi_14(closes)
    latest_close = float(latest.close) if latest and latest.close is not None else None
    latest_volume = float(latest.volume) if latest and latest.volume is not None else None
    avg_volume = sum(volumes[-20:]) / min(len(volumes), 20) if volumes else None
    recent = candles[-20:]
    support = min((float(candle.low) for candle in recent if candle.low is not None), default=None)
    resistance = max((float(candle.high) for candle in recent if candle.high is not None), default=None)
    technical_bias = "NEUTRAL"
    if latest_close is not None and sma20 is not None and sma50 is not None:
        technical_bias = "BULLISH" if latest_close > sma20 and latest_close > sma50 else "BEARISH" if latest_close < sma20 and latest_close < sma50 else "NEUTRAL"
    trade_levels: dict[str, float | str | None] = {"direction": technical_bias, "entry": latest_close, "stop": None, "target": None, "support": support, "resistance": resistance}
    if technical_bias == "BULLISH" and latest_close is not None and support is not None and support < latest_close:
        risk = latest_close - support
        trade_levels.update({"stop": round(support, 2), "target": round(latest_close + 2 * risk, 2)})
    elif technical_bias == "BEARISH" and latest_close is not None and resistance is not None and resistance > latest_close:
        risk = resistance - latest_close
        trade_levels.update({"stop": round(resistance, 2), "target": round(latest_close - 2 * risk, 2)})
    def automatic(key: str, label: str, passed: bool | None, detail: str) -> dict[str, object]:
        return {"key": key, "label": label, "source": "automatic", "status": "PASS" if passed is True else "FAIL" if passed is False else "NOT_CHECKED", "detail": detail}
    return {
        "symbol": symbol,
        "as_of": latest.date if latest else None,
        "last_close": latest_close,
        "technical_bias": technical_bias,
        "trade_levels": trade_levels,
        "checks": [
            automatic("weekly_structure", "Weekly structure", latest_close > sma50 if latest_close is not None and sma50 is not None else None, f"{technical_bias} · close vs 50-day trend proxy: {round(sma50, 2) if sma50 is not None else 'unavailable'}"),
            automatic("daily_structure", "Daily structure", latest_close > sma20 if latest_close is not None and sma20 is not None else None, f"{technical_bias} · close vs 20-day average: {round(sma20, 2) if sma20 is not None else 'unavailable'}"),
            automatic("rsi", "RSI (14)", rsi >= 50 if rsi is not None else None, f"RSI: {rsi if rsi is not None else 'unavailable'}"),
            automatic("volume_liquidity", "Volume and liquidity", latest_volume >= avg_volume if latest_volume is not None and avg_volume is not None else None, f"Latest volume vs 20-day average: {int(latest_volume) if latest_volume is not None else 'unavailable'}"),
            {"key": "intraday_confirmation", "label": "15-minute confirmation", "source": "manual", "status": "NOT_CHECKED", "detail": "Review chart manually"},
            {"key": "entry_stop_target", "label": "Entry, stop and target", "source": "manual", "status": "NOT_CHECKED", "detail": "Set in Trade Plan"},
            {"key": "sector_context", "label": "Sector context", "source": "manual", "status": "NOT_CHECKED", "detail": "Review Market Maps"},
            {"key": "gcd_seasonality", "label": "GCD and seasonality", "source": "manual", "status": "NOT_CHECKED", "detail": "Review GCD Cycles"},
            {"key": "news_risk", "label": "News / event risk", "source": "manual", "status": "NOT_CHECKED", "detail": "Manual review"},
        ],
    }


@router.get("/portfolios/{portfolio_id}/trade-gate/{symbol}")
def get_trade_gate(portfolio_id: str, symbol: str, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    result = _auto_trade_gate(db, symbol.strip().upper())
    review = db.scalar(select(TradeGateReview).where(TradeGateReview.portfolio_id == portfolio_id, TradeGateReview.symbol == result["symbol"]).order_by(desc(TradeGateReview.updated_at)))
    if review:
        result["saved_review"] = {"review_id": review.review_id, "setup": review.setup, "decision": review.decision, "checklist": review.checklist_json, "notes": review.notes, "reviewed_on": review.reviewed_on}
    return result


@router.post("/portfolios/{portfolio_id}/trade-gate")
def save_trade_gate(portfolio_id: str, payload: TradeGateReviewRequest, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    allowed = {"SEND_TO_TRADE_PLAN", "WATCH", "DO_NOT_TRADE", "OVERRIDE"}
    if payload.decision not in allowed:
        raise HTTPException(status_code=422, detail="Invalid Trade Gate decision")
    row = TradeGateReview(review_id=str(uuid4()), portfolio_id=portfolio_id, symbol=payload.symbol.strip().upper(), setup=payload.setup, decision=payload.decision, checklist_json=payload.checklist, notes=payload.notes, reviewed_on=payload.reviewed_on)
    db.add(row)
    db.commit()
    return {"review_id": row.review_id, "symbol": row.symbol, "decision": row.decision, "reviewed_on": row.reviewed_on}


@router.get("/portfolios/{portfolio_id}/performance")
def portfolio_performance(portfolio_id: str, request: Request, year: int | None = None, month: int | None = None, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    positions = db.scalars(select(PositionRecord).where(PositionRecord.portfolio_id == portfolio_id)).all()
    position_map = {position.position_id: position for position in positions}
    exits = db.scalars(select(PositionExit).where(PositionExit.position_id.in_(list(position_map))).order_by(desc(PositionExit.exited_on), desc(PositionExit.created_at))).all() if position_map else []
    additions = db.scalars(select(PositionAddition).where(PositionAddition.position_id.in_(list(position_map))).order_by(desc(PositionAddition.added_on), desc(PositionAddition.created_at))).all() if position_map else []
    exit_events = [{"event": "Exit" if exit_row.is_final_exit else "Partial exit", "symbol": position_map[exit_row.position_id].symbol, "instrument_type": position_map[exit_row.position_id].instrument_type, "setup": position_map[exit_row.position_id].setup or "Unclassified", "thesis": position_map[exit_row.position_id].thesis, "date": exit_row.exited_on, **_exit_payload(position_map[exit_row.position_id], exit_row)} for exit_row in exits]
    addition_events = [{"event": "Added shares", "symbol": position_map[addition.position_id].symbol, "date": addition.added_on, "quantity": addition.quantity, "entry_price": float(addition.entry_price), "charges": float(addition.charges or 0), "notes": addition.notes} for addition in additions]
    net_values = [float(event["realised_pnl"]) for event in exit_events]
    wins = [value for value in net_values if value > 0]
    losses = [value for value in net_values if value < 0]
    today = date.today()
    week_start = today.fromordinal(today.toordinal() - today.weekday())
    month_start = today.replace(day=1)
    def realised_since(start: date) -> float:
        return round(sum(float(event["realised_pnl"]) for event in exit_events if event["date"] >= start), 2)
    def instrument_category(instrument_type: str) -> str:
        if instrument_type == "INDEX":
            return "Index"
        if instrument_type == "FUTURE":
            return "Future"
        if instrument_type in {"INDEX_OPTION", "STOCK_OPTION"}:
            return "Option"
        if instrument_type == "EQUITY":
            return "Stock"
        return "Other"
    by_day: dict[date, dict[str, object]] = {}
    for event in exit_events:
        entry = by_day.setdefault(event["date"], {"date": event["date"], "net_pnl": 0.0, "exit_count": 0, "categories": {}, "events": []})
        entry["net_pnl"] = round(float(entry["net_pnl"]) + float(event["realised_pnl"]), 2)
        entry["exit_count"] = int(entry["exit_count"]) + 1
        category = instrument_category(str(event["instrument_type"]))
        categories = entry["categories"]
        assert isinstance(categories, dict)
        categories[category] = round(float(categories.get(category, 0)) + float(event["realised_pnl"]), 2)
        events = entry["events"]
        assert isinstance(events, list)
        events.append({"symbol": event["symbol"], "category": category, "instrument_type": event["instrument_type"], "setup": event["setup"], "event": event["event"], "quantity": event["quantity"], "exit_price": event["exit_price"], "charges": event["charges"], "realised_pnl": event["realised_pnl"], "exit_reason": event["exit_reason"], "notes": event["notes"]})
    setups: dict[str, list[dict[str, object]]] = {}
    for event in exit_events:
        setups.setdefault(str(event["setup"]), []).append(event)
    setup_analysis = []
    for setup, events in setups.items():
        values = [float(event["realised_pnl"]) for event in events]
        wins_for_setup = [value for value in values if value > 0]
        r_values = [float(event["r_multiple"]) for event in events if event["r_multiple"] is not None]
        setup_analysis.append({"setup": setup, "trades": len(events), "wins": len(wins_for_setup), "losses": len([value for value in values if value < 0]), "win_rate": round(len(wins_for_setup) / len(events) * 100, 1) if events else None, "net_pnl": round(sum(values), 2), "average_r": round(sum(r_values) / len(r_values), 2) if r_values else None})
    selected_year = year or today.year
    selected_month = month or today.month
    if not 1 <= selected_month <= 12:
        raise HTTPException(status_code=422, detail="Month must be between 1 and 12")
    calendar = [entry for entry in by_day.values() if entry["date"].year == selected_year and entry["date"].month == selected_month]
    return {"summary": {"realised_events": len(exit_events), "win_rate": round(len(wins) / len(net_values) * 100, 1) if net_values else None, "net_pnl": round(sum(net_values), 2), "average_win": round(sum(wins) / len(wins), 2) if wins else None, "average_loss": round(sum(losses) / len(losses), 2) if losses else None, "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else None, "today_pnl": realised_since(today), "week_pnl": realised_since(week_start), "month_pnl": realised_since(month_start)}, "calendar": sorted(calendar, key=lambda entry: entry["date"]), "calendar_month": {"year": selected_year, "month": selected_month}, "setup_analysis": sorted(setup_analysis, key=lambda entry: float(entry["net_pnl"]), reverse=True), "ledger": sorted(exit_events + addition_events, key=lambda event: event["date"], reverse=True)}


@router.get("/portfolios/{portfolio_id}/journal")
def get_daily_journal(portfolio_id: str, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    rows = db.scalars(select(DailyJournalEntry).where(DailyJournalEntry.portfolio_id == portfolio_id).order_by(desc(DailyJournalEntry.entry_date), desc(DailyJournalEntry.created_at)).limit(60)).all()
    return {"entries": [{"journal_id": row.journal_id, "entry_date": row.entry_date, "notes": row.notes} for row in rows]}


@router.post("/portfolios/{portfolio_id}/journal", status_code=status.HTTP_201_CREATED)
def save_daily_journal(portfolio_id: str, payload: DailyJournalRequest, request: Request, db: Session = Depends(get_db)):
    _portfolio_session(db, request, portfolio_id)
    row = DailyJournalEntry(journal_id=str(uuid4()), portfolio_id=portfolio_id, entry_date=payload.entry_date, notes=payload.notes.strip())
    db.add(row)
    db.commit()
    return {"journal_id": row.journal_id, "entry_date": row.entry_date, "notes": row.notes}


@router.get("/desk")
def get_watchlist_desk(db: Session = Depends(get_db)):
    """Personal desk data only; scanner memberships and source outputs stay read-only."""
    rows = db.scalars(select(ManualWatchlistItem).order_by(ManualWatchlistItem.updated_at.desc())).all()
    symbols = [row.symbol for row in rows]
    flags = _desk_flags(db)
    memberships = db.scalars(select(WatchlistListMember)).all()
    lists_by_symbol: dict[str, list[dict[str, str]]] = {}
    list_rows = db.scalars(select(WatchlistList).order_by(WatchlistList.sort_order, WatchlistList.name)).all()
    list_names = {row.list_id: row.name for row in list_rows}
    for member in memberships:
        if member.list_id in list_names:
            lists_by_symbol.setdefault(member.symbol, []).append({"list_id": member.list_id, "name": list_names[member.list_id], "source": member.source})
    positions = db.scalars(select(PositionRecord).where(PositionRecord.status == "OPEN").order_by(desc(PositionRecord.opened_on))).all()
    closes = _desk_closes(db, list({*symbols, *(row.symbol for row in positions)}))
    plans = db.scalars(select(RiskPlan).order_by(desc(RiskPlan.created_at)).limit(12)).all()
    tracker = db.scalar(select(TradingTrackerImport).order_by(desc(TradingTrackerImport.imported_at)).limit(1))
    return {
        "lists": [{"list_id": row.list_id, "name": row.name, "sort_order": row.sort_order} for row in list_rows],
        "items": [{"symbol": row.symbol, "notes": row.notes, "flags": flags.get(row.symbol, []), "lists": lists_by_symbol.get(row.symbol, []), "last_close": closes.get(row.symbol, {}).get("close"), "last_close_as_of": closes.get(row.symbol, {}).get("as_of"), "created_at": row.created_at, "updated_at": row.updated_at} for row in rows],
        "available_flags": MANUAL_FLAGS,
        "risk_plans": [{"plan_id": row.plan_id, "symbol": row.symbol, "direction": row.direction, "capital_available": float(row.capital_available), "max_loss": float(row.max_loss), "entry_price": float(row.entry_price), "stop_loss": float(row.stop_loss), "target_price": float(row.target_price) if row.target_price is not None else None, "quantity": row.quantity, "notes": row.notes, "created_at": row.created_at} for row in plans],
        "positions": [{"position_id": row.position_id, "symbol": row.symbol, "direction": row.direction, "opened_on": row.opened_on, "entry_price": float(row.entry_price), "quantity": row.quantity, "stop_loss": float(row.stop_loss), "target_price": float(row.target_price) if row.target_price is not None else None, "notes": row.notes, "last_close": closes.get(row.symbol, {}).get("close"), "last_close_as_of": closes.get(row.symbol, {}).get("as_of")} for row in positions],
        "tracker_import": ({"import_id": tracker.import_id, "source_filename": tracker.source_filename, "imported_at": tracker.imported_at, "snapshot": tracker.snapshot_json} if tracker else None),
    }


@router.post("/desk/lists", status_code=status.HTTP_201_CREATED)
def create_watchlist_list(payload: WatchlistListRequest, db: Session = Depends(get_db)):
    """Create an empty, user-named personal list without touching existing lists."""
    name = " ".join(payload.name.split())
    if not name:
        raise HTTPException(status_code=422, detail="Watchlist name is required")
    duplicate = db.scalar(
        select(WatchlistList).where(func.lower(WatchlistList.name) == name.lower())
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="A watchlist with this name already exists")
    last_sort = db.scalar(select(func.max(WatchlistList.sort_order)))
    row = WatchlistList(
        list_id=str(uuid4()),
        name=name,
        sort_order=(last_sort if last_sort is not None else -1) + 1,
    )
    db.add(row)
    db.commit()
    return {"list_id": row.list_id, "name": row.name, "sort_order": row.sort_order}


@router.post("/desk/tracker-import", status_code=status.HTTP_201_CREATED)
async def import_trading_tracker(request: Request, db: Session = Depends(get_db)):
    """Save a parsed personal tracker snapshot without modifying its workbook."""
    content = await request.body()
    if not content:
        raise HTTPException(status_code=422, detail="Choose an Excel file before importing.")
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="This tracker is too large. Use an .xlsx file under 8 MB.")
    snapshot = _parse_trading_tracker_snapshot(content)
    filename = (request.headers.get("x-jovado-filename") or "Trading_Tracker.xlsx").strip()[:240]
    row = TradingTrackerImport(import_id=str(uuid4()), source_filename=filename, snapshot_json=snapshot)
    db.add(row)
    db.commit()
    return {
        "import_id": row.import_id,
        "source_filename": row.source_filename,
        "counts": {
            "watchlist": len(snapshot["watchlist"]),
            "positions": len(snapshot["positions"]),
            "partial_exits": len(snapshot["partial_exits"]),
            "trade_journal": len(snapshot["trade_journal"]),
        },
    }


@router.post("/desk/items")
def save_desk_watchlist_item(payload: DeskWatchlistItemRequest, db: Session = Depends(get_db)):
    symbol = payload.symbol.strip().upper()
    if not symbol:
        raise HTTPException(status_code=422, detail="Symbol is required")
    if db.get(WatchlistList, payload.list_id) is None:
        raise HTTPException(status_code=422, detail="Unknown watchlist")
    allowed = {item["key"]: item for item in MANUAL_FLAGS}
    unknown = sorted(set(payload.flags) - set(allowed))
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown flag: {', '.join(unknown)}")
    now = datetime.now(timezone.utc)
    row = db.get(ManualWatchlistItem, symbol)
    if row is None:
        row = ManualWatchlistItem(symbol=symbol, notes=payload.notes, created_at=now, updated_at=now)
        db.add(row)
        db.flush()
    else:
        row.notes = payload.notes
        row.updated_at = now
    existing = {flag.flag_key: flag for flag in db.scalars(select(ManualWatchlistFlag).where(ManualWatchlistFlag.symbol == symbol)).all()}
    for key, flag in existing.items():
        if key not in payload.flags:
            db.delete(flag)
    for key in payload.flags:
        if key not in existing:
            spec = allowed[key]
            db.add(ManualWatchlistFlag(flag_id=str(uuid4()), symbol=symbol, flag_key=key, label=spec["label"], color=spec["color"]))
    if db.scalar(select(WatchlistListMember).where(WatchlistListMember.list_id == payload.list_id, WatchlistListMember.symbol == symbol)) is None:
        db.add(WatchlistListMember(membership_id=str(uuid4()), list_id=payload.list_id, symbol=symbol, source=payload.source.strip()[:80] or "manual", added_at=now))
    db.commit()
    return {"symbol": symbol, "list_id": payload.list_id}


@router.post("/desk/risk-plans", status_code=status.HTTP_201_CREATED)
def create_risk_plan(payload: RiskPlanRequest, db: Session = Depends(get_db)):
    direction, sizing_mode, quantity, risk_per_share, reward_risk, capital_required, maximum_loss = _risk_plan_values(payload)
    instrument_type, expiry_date, strike_price, option_side, lot_size = _instrument_fields(payload.instrument_type, payload.expiry_date, payload.strike_price, payload.option_side, payload.lot_size)
    row = RiskPlan(plan_id=str(uuid4()), symbol=payload.symbol.strip().upper(), direction=direction, capital_available=capital_required, max_loss=maximum_loss, entry_price=payload.entry_price, stop_loss=payload.stop_loss, target_price=payload.target_price, quantity=quantity, sizing_mode=sizing_mode, instrument_type=instrument_type, expiry_date=expiry_date, strike_price=strike_price, option_side=option_side, lot_size=lot_size, setup=payload.setup.strip() if payload.setup else None, thesis=payload.thesis.strip() if payload.thesis else None, notes=payload.notes)
    db.add(row)
    db.commit()
    return {"plan_id": row.plan_id, "symbol": row.symbol, "quantity": quantity, "risk_per_share": risk_per_share, "capital_required": capital_required, "maximum_loss": maximum_loss, "reward_risk": reward_risk}


@router.post("/desk/positions", status_code=status.HTTP_201_CREATED)
def create_position_record(payload: PositionRecordRequest, db: Session = Depends(get_db)):
    direction = payload.direction.strip().upper()
    if direction not in {"LONG", "SHORT"}:
        raise HTTPException(status_code=422, detail="Direction must be LONG or SHORT")
    instrument_type, expiry_date, strike_price, option_side, lot_size = _instrument_fields(payload.instrument_type, payload.expiry_date, payload.strike_price, payload.option_side, payload.lot_size)
    row = PositionRecord(position_id=str(uuid4()), symbol=payload.symbol.strip().upper(), direction=direction, opened_on=payload.opened_on, entry_price=payload.entry_price, quantity=payload.quantity, stop_loss=payload.stop_loss, target_price=payload.target_price, instrument_type=instrument_type, expiry_date=expiry_date, strike_price=strike_price, option_side=option_side, lot_size=lot_size, setup=payload.setup.strip() if payload.setup else None, thesis=payload.thesis.strip() if payload.thesis else None, notes=payload.notes)
    db.add(row)
    db.commit()
    return {"position_id": row.position_id, "symbol": row.symbol}
