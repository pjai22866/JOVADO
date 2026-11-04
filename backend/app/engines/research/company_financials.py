"""On-demand financial statements; reported values stay separate from estimates."""
from datetime import UTC, datetime
from functools import lru_cache
from math import isfinite


def statement_view(frame, *, currency: str | None, today: str) -> dict:
    if frame is None or frame.empty:
        return {"status": "UNAVAILABLE", "periods": [], "rows": [], "reason": "No statement returned by source."}
    columns = [(column, str(column.date())) for column in frame.columns if hasattr(column, "date") and str(column.date()) <= today]
    columns.sort(key=lambda pair: pair[1], reverse=True)
    periods = [period for _, period in columns]
    rows = []
    for label, series in frame.iterrows():
        values = []
        for column, _ in columns:
            try:
                value = float(series[column])
                values.append(value if isfinite(value) else None)
            except (TypeError, ValueError):
                values.append(None)
        if any(value is not None for value in values):
            rows.append({"label": str(label), "values": values})
    return {"status": "READY" if rows and periods else "UNAVAILABLE", "currency": currency, "periods": periods, "rows": rows, "reason": None if rows and periods else "No dated statement values returned by source."}


def get_company_financials(symbol: str) -> dict:
    from app.engines.research.financial_history import load_preferred_history, save_capture, safe_symbol
    from sqlalchemy.exc import ProgrammingError
    symbol = safe_symbol(symbol)
    try:
        saved = load_preferred_history(symbol)
        if saved:
            return saved
    except ProgrammingError:
        # Compatibility during deployment before the new migration is applied.
        return _cached_financials(symbol, int(datetime.now(tz=UTC).timestamp() // 1800))
    payload = _cached_financials(symbol, int(datetime.now(tz=UTC).timestamp() // 1800))
    return save_capture(payload) or payload


@lru_cache(maxsize=64)
def _cached_financials(symbol: str, bucket: int) -> dict:
    now = datetime.now(tz=UTC)
    result = {"symbol": symbol, "status": "UNAVAILABLE", "source": "Yahoo Finance", "retrieved_at": now.isoformat(), "currency": None, "basis": "Provider-reported statements; consolidation basis is not supplied and is not inferred.", "statements": {}, "reason": None, "source_outcome": "TEMPORARY_ERROR"}
    try:
        import yfinance as yf
        ticker = yf.Ticker(f"{symbol}.NS")
        info = ticker.get_info()
        if str(info.get("symbol", "")).upper() != f"{symbol}.NS" or info.get("exchange") not in {"NSI", "NSE"} or info.get("quoteType") != "EQUITY":
            result["source_outcome"] = "IDENTITY_MISMATCH"
            result["reason"] = "Financial source identity did not match this NSE equity."
            return result
        from app.integrations.market_data.research_v2_supplemental import parse_yahoo_company_facts
        result["company_facts"] = parse_yahoo_company_facts(info, symbol, now).model_dump(mode="json")
        currency = info.get("financialCurrency")
        result["currency"] = currency
        errors = 0
        for period in ("annual", "quarterly"):
            for kind, attribute in (("income", "financials"), ("balance", "balance_sheet"), ("cash", "cashflow")):
                key = f"{period}_{kind}"
                try:
                    frame = getattr(ticker, f"quarterly_{attribute}" if period == "quarterly" else attribute)
                    result["statements"][key] = statement_view(frame, currency=currency, today=now.date().isoformat())
                except Exception:
                    errors += 1
                    result["statements"][key] = {"status": "UNAVAILABLE", "periods": [], "rows": [], "reason": "Statement source temporarily unavailable."}
        count = sum(s["status"] == "READY" for s in result["statements"].values())
        result["status"] = "READY" if count == 6 else "PARTIAL" if count else "UNAVAILABLE"
        result["source_outcome"] = "PARTIAL_ERROR" if count and errors else "SUCCESS" if count else "TEMPORARY_ERROR" if errors else "NO_STATEMENTS"
        from app.engines.research.financial_momentum import capture_adjusted_prices
        if count:
            result["momentum_history"] = capture_adjusted_prices(ticker,now)
        if not count:
            result["reason"] = "Financial source temporarily unavailable." if errors else "No financial statements returned for this equity; missing values are not estimated."
    except Exception:
        result["reason"] = "Financial source temporarily unavailable."
    return result
