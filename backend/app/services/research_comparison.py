"""On-demand audit: both methods receive identical confirmed candles."""
def compare_engines(snapshot, report):
    import pandas as pd
    from app.domains.chart_intelligence.advanced import _timeframe_criteria, _json_safe

    mapping = {"M": "1m", "W": "1w", "D": "1d", "1H": "1h", "15m": "15m"}
    rows = []
    for frame in snapshot.timeframes:
        tf = frame.timeframe.value
        new = next(item for item in report.reports.trend.timeframes if item.timeframe == frame.timeframe)
        rsi = next(item for item in report.reports.rsi_momentum.timeframes if item.timeframe == frame.timeframe)
        candles = frame.confirmed_candles
        old = {}
        error = None
        if candles and frame.status.value == "READY":
            data = pd.DataFrame([dict(date=c.end_at, open=float(c.open), high=float(c.high),
                low=float(c.low), close=float(c.close), volume=float(c.volume) if c.volume is not None else float("nan")) for c in candles])
            try:
                old = _json_safe(_timeframe_criteria(data, mapping[tf]))
            except Exception as exc:
                error = f"Legacy calculation unavailable ({type(exc).__name__})."
        else:
            error = "No ready confirmed series."
        rows.append({"timeframe": tf, "candles": len(candles),
            "confirmed_through": frame.confirmed_through,
            "legacy_trend": old.get("overall", "UNAVAILABLE"),
            "canonical_trend": new.state.value,
            "canonical_health": new.health.state.value if new.health else None,
            "canonical_rsi": rsi.rsi14,
            "legacy_evidence": old, "legacy_error": error})
    return {"snapshot_id": snapshot.snapshot_id, "as_of": snapshot.as_of,
        "same_confirmed_candles": True, "rows": rows,
        "note": "Legacy overall is a composite verdict; canonical trend is a trend classification. A label difference alone does not prove either is correct. Comparison never changes the active strategy."}
