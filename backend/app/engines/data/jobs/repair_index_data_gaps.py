"""Bounded, repeatable recovery of missing index-constituent history.

Never rename old equities, manufacture dummy prices, or turn absent delivery
into zero. Official bhavcopies fill missing fields; broker daily candles may
fill absent REIT price rows only, leaving delivery unknown until NSE supplies it.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import csv
import io
import hashlib
import json
import math

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine, SessionLocal
from app.db.models.prices import Price
from app.engines.data.jobs.refresh_nse_eod_prices import _download_csv, parse_nse_eod_csv, _nse_url
from app.engines.data.upstox.candles import fetch_historical_candles
from app.engines.data.upstox.instruments import _download_nse_instrument_records
from app.services.index_data_integrity import is_session


def _save_audit(scope: str, payload: dict) -> None:
    with engine.begin() as connection:
        connection.execute(text('''INSERT INTO india.index_data_recovery_audit(scope,payload,updated_at)
            VALUES (:scope,CAST(:payload AS jsonb),CURRENT_TIMESTAMP)
            ON CONFLICT(scope) DO UPDATE SET payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at'''),
            {"scope": scope, "payload": json.dumps(payload, default=str)})


def recover_official_session(day: date, symbols: set[str]) -> dict:
    """Only fill absent canonical fields; do not overwrite good price history."""
    try:
        raw = _download_csv(day)
        dated_rows = list(csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))))
        source_dates = {datetime.strptime(str(r.get(" DATE1") or r.get("DATE1") or "").strip(), "%d-%b-%Y").date() for r in dated_rows}
        if source_dates != {day}:
            raise ValueError(f"NSE response dates {source_dates} do not match requested session {day}")
        selected = [row for row in parse_nse_eod_csv(raw) if row.symbol in symbols]
        payload = [{"symbol": r.symbol, "date": day, "open": r.open, "high": r.high,
            "low": r.low, "close": r.close, "volume": r.volume, "deliv_pct": r.deliv_pct, "deliv_qty": r.deliv_qty, "series": r.series} for r in selected]
        with engine.begin() as connection:
            for item in payload:
                stmt = pg_insert(Price).values(**item)
                # Delivery is safe to attach only if the OHLC basis agrees.
                connection.execute(stmt.on_conflict_do_update(index_elements=["symbol", "date"],
                    set_={"deliv_pct": stmt.excluded.deliv_pct, "deliv_qty": stmt.excluded.deliv_qty, "series": stmt.excluded.series},
                    where=(Price.deliv_pct.is_(None) & (Price.close == stmt.excluded.close)
                        & (Price.open == stmt.excluded.open) & (Price.high == stmt.excluded.high)
                        & (Price.low == stmt.excluded.low))))
        result = {"date": str(day), "status": "VERIFIED", "source_url": _nse_url(day),
            "sha256": hashlib.sha256(raw.encode()).hexdigest(), "matched": len(selected),
            "source_delivery_unpublished": [r.symbol for r in selected if r.deliv_pct is None]}
    except Exception as exc:
        result = {"date": str(day), "status": "FAILED", "reason": str(exc)}
    _save_audit(f"official:{day}", result)
    return result


def current_index_gap_report(source_through: date) -> dict:
    """Explain unresolved source limitations without silently dropping members."""
    with engine.connect() as connection:
        missing = [dict(row) for row in connection.execute(text('''
            SELECT ic.symbol,MAX(p.date) AS last_price
            FROM india.index_constituents ic JOIN india.indices i USING(index_name)
            LEFT JOIN india.prices p ON p.symbol=ic.symbol AND p.date<=:day
            WHERE i.category<>'F&O' GROUP BY ic.symbol
            HAVING MAX(p.date) IS DISTINCT FROM :day ORDER BY ic.symbol'''), {"day": source_through}).mappings()]
        delivery = connection.execute(text('''SELECT p.symbol FROM india.prices p WHERE p.date=:day AND p.deliv_pct IS NULL
            AND EXISTS(SELECT 1 FROM india.index_constituents ic JOIN india.indices i USING(index_name)
                WHERE ic.symbol=p.symbol AND i.category<>'F&O') ORDER BY p.symbol'''), {"day": source_through}).scalars().all()
    for row in missing:
        row["reason"] = "OFFICIAL_LIST_PLACEHOLDER" if row["symbol"].startswith("DUMMY") else "REFERENCE_REVIEW_NO_CURRENT_PROVIDER_PRICE"
    result = {"as_of": str(source_through), "missing_prices": missing, "delivery_unpublished": delivery,
        "policy": "Keep original membership and unknown values; no invented data or guessed symbol renames."}
    _save_audit("current_index_gaps", result)
    return result


def repair_declared_holiday_prices() -> dict:
    """Archive false holiday bars and repair only provably affected returns.

    Existing imported seasonality that cannot be tied to the tainted price
    basis is left unchanged and explicitly reported for source review.
    """
    with engine.begin() as connection:
        affected = connection.execute(text('''
            SELECT m.symbol,m.year,m.month,m.ret_pct,e.close AS end_close,b.close AS base_close,
                make_date(m.year,m.month,1) AS month_start
            FROM india.monthly_returns m
            JOIN LATERAL (SELECT date,close FROM india.prices p WHERE p.symbol=m.symbol
                AND p.date>=make_date(m.year,m.month,1)
                AND p.date<(make_date(m.year,m.month,1)+INTERVAL '1 month')
                ORDER BY p.date DESC LIMIT 1) e ON TRUE
            JOIN LATERAL (SELECT date,close FROM india.prices p WHERE p.symbol=m.symbol
                AND p.date<make_date(m.year,m.month,1) ORDER BY p.date DESC LIMIT 1) b ON TRUE
            WHERE m.year=2026 AND b.close>0 AND EXISTS(SELECT 1 FROM india.rejected_market_dates d
                WHERE d.date=e.date OR d.date=b.date)''')).mappings().all()
        connection.execute(text('''INSERT INTO india.price_calendar_quarantine(symbol,date,payload,reason,quarantined_at)
            SELECT p.symbol,p.date,to_jsonb(p),'Declared NSE holiday: '||d.source_ref,CURRENT_TIMESTAMP
            FROM india.prices p JOIN india.rejected_market_dates d ON d.date=p.date
            ON CONFLICT(symbol,date) DO NOTHING'''))
        removed = len(connection.execute(text('''DELETE FROM india.prices p USING india.rejected_market_dates d
            WHERE p.date=d.date RETURNING p.symbol''')).all())
        corrected = 0
        unresolved = []
        for row in affected:
            new = connection.execute(text('''SELECT ROUND((e.close/b.close-1)*100,4) FROM
                (SELECT close FROM india.prices WHERE symbol=:symbol AND date>=:start
                    AND date<(:start+INTERVAL '1 month') ORDER BY date DESC LIMIT 1) e,
                (SELECT close FROM india.prices WHERE symbol=:symbol AND date<:start ORDER BY date DESC LIMIT 1) b
                WHERE b.close>0'''), {"symbol":row["symbol"],"start":row["month_start"]}).scalar()
            old = row["ret_pct"]
            if new is None or old is None or abs(new-old)<=Decimal('0.01'):
                continue
            tainted = (row["end_close"]/row["base_close"]-1)*100
            status = "CORRECTED" if abs(tainted-old)<=Decimal('0.01') else "SOURCE_REVIEW"
            audit = {"symbol":row["symbol"],"year":row["year"],"month":row["month"],
                "old_return":str(old),"verified_daily_basis_return":str(new),"status":status,
                "reason":"Original daily-price endpoint was on a declared NSE holiday"}
            connection.execute(text('''INSERT INTO india.index_data_recovery_audit(scope,payload,updated_at)
                VALUES(:scope,CAST(:payload AS jsonb),CURRENT_TIMESTAMP) ON CONFLICT(scope) DO NOTHING'''),
                {"scope":f"calendar-month:{row['symbol']}:{row['year']}:{row['month']}","payload":json.dumps(audit)})
            if status=="CORRECTED":
                connection.execute(text('''UPDATE india.monthly_returns SET ret_pct=:value
                    WHERE symbol=:symbol AND year=:year AND month=:month'''),
                    {"symbol":row["symbol"],"year":row["year"],"month":row["month"],"value":new})
                corrected+=1
            else:
                unresolved.append(audit)
    result = {"holiday_price_rows_quarantined":removed,"monthly_returns_corrected":corrected,
        "monthly_source_review":len(unresolved),"unresolved":unresolved}
    _save_audit("price-calendar-repair",result)
    return result


def resolve_calendar_months_from_official_reports() -> dict:
    """Resolve tainted monthly endpoints against original NSE session reports."""
    from app.services.market_data_freshness import latest_completed_market_date
    through,_ = latest_completed_market_date()
    boundaries = {}
    for month in range(1,through.month):
        before = date(through.year,month,1)-timedelta(days=1)
        end = date(through.year,month+1,1)-timedelta(days=1)
        while not is_session(before): before-=timedelta(days=1)
        while not is_session(end): end-=timedelta(days=1)
        boundaries[month]=(before,end)
    reports = {}
    for day in sorted({day for pair in boundaries.values() for day in pair}):
        raw = _download_csv(day)
        parse_nse_eod_csv(raw)  # Prove this is a substantial, valid NSE report.
        # Some no-trade sessions publish a valid reference close with zero
        # open/high/low. That is not a valid candle, but is valid close evidence.
        closes = {}
        for original in csv.DictReader(io.StringIO(raw.lstrip('\ufeff'))):
            row = {key.strip():value.strip() for key,value in original.items() if key}
            if row.get('SERIES') not in {'EQ','BE','BZ','SM','ST','IV','RR'}:
                continue
            try:
                value = Decimal(row['CLOSE_PRICE'])
                if value.is_finite() and value>0:
                    closes[row['SYMBOL']] = value
            except (KeyError, ArithmeticError):
                continue
        reports[day] = closes
    corrected = 0
    unresolved = []
    with engine.begin() as connection:
        reviews = connection.execute(text("SELECT scope,payload FROM india.index_data_recovery_audit WHERE scope LIKE 'calendar-month:%' AND payload->>'status'='SOURCE_REVIEW'")).all()
        for scope,audit in reviews:
            pair = boundaries.get(audit['month'])
            if pair is None:
                audit['status']='INCOMPLETE_MONTH_EXCLUDED'
                connection.execute(text('''UPDATE india.index_data_recovery_audit SET payload=CAST(:payload AS jsonb),updated_at=CURRENT_TIMESTAMP
                    WHERE scope=:scope'''),{'scope':scope,'payload':json.dumps(audit)})
                unresolved.append(audit['symbol']); continue
            before,end = pair
            base = reports[before].get(audit['symbol'])
            last = reports[end].get(audit['symbol'])
            if not base or not last:
                # Keep the row and its archived original, but do not let an
                # unverified return enter a win-rate or average calculation.
                connection.execute(text('''UPDATE india.monthly_returns SET ret_pct=NULL
                    WHERE symbol=:symbol AND year=:year AND month=:month'''),
                    {'symbol':audit['symbol'],'year':audit['year'],'month':audit['month']})
                audit.update({'status':'SOURCE_NOT_PUBLISHED','source_urls':[_nse_url(before),_nse_url(end)]})
                connection.execute(text('''UPDATE india.index_data_recovery_audit SET payload=CAST(:payload AS jsonb),updated_at=CURRENT_TIMESTAMP
                    WHERE scope=:scope'''),{'scope':scope,'payload':json.dumps(audit)})
                unresolved.append(audit['symbol']); continue
            value = round((last/base-1)*100,4)
            connection.execute(text('''UPDATE india.monthly_returns SET ret_pct=:value
                WHERE symbol=:symbol AND year=:year AND month=:month'''),
                {'value':value,'symbol':audit['symbol'],'year':audit['year'],'month':audit['month']})
            audit.update({'status':'OFFICIAL_REPORT_VERIFIED','official_return':str(value),
                'base_date':str(before),'end_date':str(end),'base_close':str(base),'end_close':str(last),
                'source_urls':[_nse_url(before),_nse_url(end)]})
            connection.execute(text('''UPDATE india.index_data_recovery_audit SET payload=CAST(:payload AS jsonb),updated_at=CURRENT_TIMESTAMP
                WHERE scope=:scope'''),{'scope':scope,'payload':json.dumps(audit)})
            corrected+=1
    result = {'official_report_verified_months':corrected,'unresolved_symbols':sorted(set(unresolved))}
    _save_audit('official-month-end-reconciliation',result)
    return result


def validated_candle(symbol: str, row: dict, end: date) -> dict | None:
    day = row["ts"].date()
    values = [float(row[key]) for key in ("open", "high", "low", "close")]
    if day > end or not is_session(day) or not all(math.isfinite(v) and v > 0 for v in values):
        return None
    opened, high, low, close = values
    if high < max(opened, low, close) or low > min(opened, high, close) or row["volume"] < 0:
        return None
    return {"symbol": symbol, "date": day, **{k: Decimal(str(row[k])) for k in ("open", "high", "low", "close")},
        "volume": int(row["volume"]), "deliv_pct": None}


def recover_missing_reits(source_through: date, *, earliest: date = date(2019, 1, 1)) -> dict:
    """Provider-confirmed REITs only; existing rows are never replaced."""
    with engine.connect() as connection:
        missing = set(connection.execute(text('''SELECT DISTINCT ic.symbol FROM india.index_constituents ic
            JOIN india.indices i USING(index_name) WHERE i.category<>'F&O'
            AND NOT EXISTS(SELECT 1 FROM india.prices p WHERE p.symbol=ic.symbol AND p.date=:day)'''), {"day": source_through}).scalars())
    instruments = {r["trading_symbol"]: r for r in _download_nse_instrument_records()
        if r.get("trading_symbol") in missing and r.get("segment") == "NSE_EQ" and r.get("instrument_type") == "RR"}
    results = []
    for symbol, instrument in sorted(instruments.items()):
        inserted = 0
        errors = []
        with SessionLocal() as db:
            start = earliest
            while start <= source_through:
                end = min(date(start.year, 12, 31), source_through)
                try:
                    candles = fetch_historical_candles(db, instrument["instrument_key"], "days", "1", start, end)
                    payload = [valid for row in candles if (valid := validated_candle(symbol, row, end)) is not None and valid["date"] >= start]
                    # A provider returning duplicate timestamps must not create duplicate rows.
                    payload = list({row["date"]: row for row in payload}.values())
                    with engine.begin() as connection:
                        if payload:
                            stmt = pg_insert(Price).values(payload).on_conflict_do_nothing(index_elements=["symbol", "date"]).returning(Price.date)
                            inserted += len(connection.execute(stmt).all())
                except Exception as exc:
                    errors.append({"from": str(start), "through": str(end), "reason": str(exc)})
                start = end + timedelta(days=1)
        result = {"symbol": symbol, "source": "UPSTOX_DAILY_REIT", "instrument_key": instrument["instrument_key"],
            "from": str(earliest), "through": str(source_through), "inserted": inserted, "errors": errors,
            "delivery": "NSE official backfill required; never inferred from volume"}
        _save_audit(f"reit:{symbol}", result)
        results.append(result)
    return {"reits": results, "unmapped": sorted(missing - set(instruments))}


def recover_recent_official_history(source_through: date, symbols: set[str], sessions: int = 60) -> list[dict]:
    days = []
    day = source_through
    while len(days) < sessions:
        if is_session(day):
            days.append(day)
        day -= timedelta(days=1)
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(lambda day: recover_official_session(day, symbols), days))


def recover_unseasoned_price_history(source_through: date, *, progress=None) -> dict:
    """Recover provider-confirmed current symbols lacking any seasonal history.

    Includes SME series: do not silently exclude them from the user's full
    universe. Existing daily rows remain authoritative. Reject an instrument
    if overlapping recent closes disagree, rather than mixing price bases.
    """
    with engine.connect() as connection:
        targets = set(connection.execute(text('''SELECT p.symbol FROM india.prices p WHERE p.date=:day
            AND NOT EXISTS(SELECT 1 FROM india.monthly_returns m WHERE m.symbol=p.symbol)'''), {"day": source_through}).scalars())
        listed = dict(connection.execute(text("SELECT symbol,listed FROM india.nse_symbols WHERE symbol=ANY(:symbols)"), {"symbols": sorted(targets)}).all())
        recovered = set(connection.execute(text("""SELECT payload->>'symbol' FROM india.index_data_recovery_audit
            WHERE scope LIKE 'daily-history:%' AND payload->>'through'=:day AND payload->'errors'='[]'::jsonb"""),
            {"day":str(source_through)}).scalars())
    last_month = source_through.replace(day=1) - timedelta(days=1)
    first_completed_month_start = last_month.replace(day=1)
    # A newly listed stock cannot yet have a previous-month close for its
    # first listing month. Do not repeatedly download impossible history.
    too_new = {symbol for symbol in targets if listed.get(symbol) and listed[symbol] >= first_completed_month_start}
    targets -= too_new
    targets -= recovered
    instruments = {r["trading_symbol"]: r for r in _download_nse_instrument_records()
        if r.get("segment") == "NSE_EQ" and r.get("trading_symbol") in targets}

    def recover(item):
        symbol, instrument = item
        start = max(date(2016, 1, 1), listed.get(symbol) or date(2016, 1, 1))
        inserted = 0
        errors = []
        with SessionLocal() as db:
            while start <= source_through:
                end = min(date(start.year + 9, 12, 31), source_through)
                try:
                    candles = fetch_historical_candles(db, instrument["instrument_key"], "days", "1", start, end)
                    payload = {v["date"]: v for r in candles if (v := validated_candle(symbol, r, end)) is not None and v["date"] >= start}
                    with engine.begin() as connection:
                        overlap = connection.execute(text("SELECT date,close FROM india.prices WHERE symbol=:symbol ORDER BY date DESC LIMIT 20"), {"symbol": symbol}).all()
                        if any(day in payload and abs(payload[day]["close"] - close) > Decimal("0.05") for day, close in overlap if close is not None):
                            raise ValueError("Provider close disagrees with existing price basis; review required")
                        values = list(payload.values())
                        for offset in range(0, len(values), 500):
                            stmt = pg_insert(Price).values(values[offset:offset+500]).on_conflict_do_nothing(index_elements=["symbol", "date"]).returning(Price.date)
                            inserted += len(connection.execute(stmt).all())
                except Exception as exc:
                    errors.append({"from": str(start), "through": str(end), "reason": str(exc)})
                start = end + timedelta(days=1)
        result = {"symbol": symbol, "source": "UPSTOX_DAILY_MISSING_HISTORY", "instrument_key": instrument["instrument_key"],
            "through": str(source_through), "inserted": inserted, "errors": errors}
        _save_audit(f"daily-history:{symbol}", result)
        return result

    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(recover, sorted(instruments.items())):
            results.append(result)
            if progress:
                progress(len(results), len(instruments), result)
    summary = {"as_of": str(source_through), "symbols": len(results), "inserted": sum(r["inserted"] for r in results),
        "failed": [r for r in results if r["errors"]], "unmapped": sorted(targets - set(instruments)),
        "new_listings_without_full_month": sorted(too_new)}
    _save_audit("missing-seasonality-history", summary)
    return summary
