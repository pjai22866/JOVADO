"""Match Home's Liquid Opportunity Radar against a current Home snapshot."""
from math import isfinite

FILTERS = ("Gainers", "Losers", "Gap up", "Gap down", "Near day high", "Near day low", "Unusual volume")


def _number(value):
    return isinstance(value, (int,float)) and not isinstance(value,bool) and isfinite(value)


def _measurements(row):
    price = row["price"]
    previous, opened = row.get("previous_close"), row.get("day_open")
    high, low, volume = (row.get(key) for key in ("day_high","day_low","relative_volume"))
    gap = 100*(opened/previous-1) if _number(previous) and previous>0 and _number(opened) and opened>0 else None
    values = {
        "Gainers":row["change_pct"] if row["change_pct"]>0 else None,
        "Losers":row["change_pct"] if row["change_pct"]<0 else None,
        "Gap up":gap if gap is not None and gap>=2 else None,
        "Gap down":gap if gap is not None and gap<=-2 else None,
        "Near day high":100*(price/high-1) if _number(high) and high>0 and price>=high*.995 else None,
        "Near day low":100*(price/low-1) if _number(low) and low>0 and price<=low*1.005 else None,
        "Unusual volume":volume if _number(volume) and volume>=2 else None,
    }
    covered = {"Gainers","Losers"}
    if gap is not None:
        covered.update(("Gap up","Gap down"))
    if _number(high) and high>0:
        covered.add("Near day high")
    if _number(low) and low>0:
        covered.add("Near day low")
    if _number(volume):
        covered.add("Unusual volume")
    return values, covered


def opportunity_radar(stocks, *, eligible=None, limit=2):
    results = {label:[] for label in FILTERS}
    checked = dict.fromkeys(FILTERS,0)
    for row in stocks:
        if eligible is not None and row["symbol"] not in eligible:
            continue
        if not (all(_number(row.get(k)) for k in ("turnover_proxy","price","change_pct"))
                and row["turnover_proxy"]>=10_000_000 and row["price"]>0):
            continue
        values, covered = _measurements(row)
        for label in covered:
            checked[label] += 1
        for label, value in values.items():
            if value is not None:
                results[label].append({"symbol":row["symbol"],"value":value,"change_pct":row["change_pct"]})
    for label, rows in results.items():
        rows.sort(key=lambda r:r["change_pct"], reverse=label not in ("Losers","Gap down","Near day low"))
    return {label:{"count":len(rows),"rows":rows[:limit],"checked":checked[label]} for label,rows in results.items()}
