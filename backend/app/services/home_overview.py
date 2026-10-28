"""Read-only Twin Pulse projections of the existing canonical stores."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from threading import Lock
from time import monotonic

from sqlalchemy import text

from app.domains.research_v2.fno_context import _positioning, DEFAULT_FNO_CONTEXT_CONFIG
from app.engines.research.all_index import get_index_constituents
from app.services.daily_desk import daily_desk
from app.services.market_data_freshness import INDIA_TIME

_cache, _lock = {}, Lock()


def read_overview(db):
    with _lock:
        if _cache and monotonic()-_cache["time"] < 180:
            return _cache["value"]
        value = _build(db)
        _cache.update(time=monotonic(), value=value)
        return value


def _build(db):
    result = daily_desk(db)
    day = result["price_as_of"]
    previous = db.execute(text("SELECT MAX(date) FROM india.prices WHERE date<:day"), {"day": day}).scalar()
    prices = db.execute(text("""SELECT p.symbol,p.open,p.high,p.low,p.close,p.volume,p.deliv_pct,old.close previous_close,
        CASE WHEN old.close>0 THEN (p.close/old.close-1)*100 END change_pct,
        ctx.date context_as_of,ctx.obv_trend,ctx.deliv_state,
        ctx.seasonality_return,ctx.seasonality_years
        FROM india.prices p LEFT JOIN india.prices old ON old.symbol=p.symbol AND old.date=:previous
        LEFT JOIN india.scan_hub_symbol_context ctx ON ctx.symbol=p.symbol
        WHERE p.date=:day ORDER BY p.close*p.volume DESC NULLS LAST"""),
        {"day": day, "previous": previous}).mappings().all()
    eligible = [r for r in prices if r["change_pct"] is not None]
    result["breadth"] = {"as_of": day, "previous_session": previous, "universe": len(prices),
        "covered": len(eligible), "advances": sum(r["change_pct"] > 0 for r in eligible),
        "declines": sum(r["change_pct"] < 0 for r in eligible),
        "unchanged": sum(r["change_pct"] == 0 for r in eligible),
        "scope": "Stored cash universe; common-session raw closes, not exchange-wide live breadth"}
    result["heatmap"] = [dict(r) for r in eligible[:36]]
    index_rows = db.execute(text("""SELECT index_name,date,value FROM (
        SELECT index_name,date,value,row_number() OVER(PARTITION BY index_name ORDER BY date DESC) rn
        FROM india.index_value_history WHERE source='NIFTY_INDICES_OFFICIAL' AND date<=:day
        ) r WHERE rn<=20 ORDER BY index_name,date"""), {"day": day}).mappings().all()
    grouped = defaultdict(list)
    for row in index_rows:
        grouped[row["index_name"]].append(row)
    categories = dict(db.execute(text("SELECT index_name,category FROM india.indices")).all())
    indices = []
    for name, rows in grouped.items():
        a, b = rows[-1], rows[-2] if len(rows)>1 else None
        indices.append({"name": name, "category": categories.get(name), "as_of": a["date"], "price": a["value"],
            "previous_session": b["date"] if b else None,
            "change_pct": round((float(a["value"])/float(b["value"])-1)*100, 3) if b and b["value"] else None,
            "status": "EOD" if a["date"] == day else "STALE",
            "series": [float(r["value"]) for r in rows], "daily_history": [{"as_of":str(r["date"]),"price":float(r["value"])} for r in rows], "provider": "NIFTY_INDICES_OFFICIAL"})
    result["indices"] = indices
    from app.services.home_feed_health import quote_health
    for row in indices:
        row['health'] = quote_health(row,datetime.now(INDIA_TIME),family='india')
    volume_rows = db.execute(text("""SELECT symbol,avg(volume) average,count(*) sessions FROM (
        SELECT symbol,volume,row_number() OVER(PARTITION BY symbol ORDER BY date DESC) rn
        FROM india.prices WHERE date<:day AND date>=CAST(:day AS date)-INTERVAL '45 days' AND volume>0
        ) h WHERE rn<=20 GROUP BY symbol HAVING count(*)>=5"""), {"day":day}).mappings().all()
    volumes = {r['symbol']:r for r in volume_rows}
    prices = [{**dict(r), "relative_volume": float(r['volume'])/float(volumes[r['symbol']]['average'])
        if r['symbol'] in volumes and r['volume'] is not None else None,
        "relative_volume_sessions": volumes[r['symbol']]['sessions'] if r['symbol'] in volumes else 0} for r in prices]
    from app.services.home_closing import closing_projection, expected_closing_session
    membership = db.execute(text("SELECT index_name,symbol FROM india.index_constituents")).mappings().all()
    result["closing"] = closing_projection(day, previous, prices, indices, membership, fresh=day == expected_closing_session(datetime.now(INDIA_TIME)))
    try:
        from app.services.home_intelligence import enrich
        enrich(result['closing'])
        from app.services.home_focus import build_focus
        result['closing']['focus']=build_focus(result['closing'])
    except Exception:
        result['closing']['intelligence']=None
    result["fii_dii"] = [dict(r) for r in db.execute(text(
        "SELECT * FROM india.fii_dii ORDER BY date DESC LIMIT 40")).mappings().all()]
    result["fii_scope"] = "Stored NSE cash report import; provisional, not live orders; original historical provenance remains to be audited"
    flows = result["fii_dii"]
    result["flow_totals"] = {}
    for label, rows in (("5D", flows[:5]), ("20D", flows[:20]),
                        ("MTD", [r for r in flows if flows and r["date"].month == flows[0]["date"].month and r["date"].year == flows[0]["date"].year])):
        result["flow_totals"][label] = {"sessions": len(rows), **{
            key: sum(float(r[key]) for r in rows if r[key] is not None)
            for key in ("fii_net", "dii_net")}}
    fo_date = db.execute(text("SELECT MAX(date) FROM india.fo_oi")).scalar()
    prev_fo = db.execute(text("SELECT MAX(date) FROM india.fo_oi WHERE date<:day"), {"day": fo_date}).scalar()
    futures = db.execute(text("""WITH current AS (
        SELECT DISTINCT ON(symbol) symbol,expiry,close,oi FROM india.fo_oi
        WHERE date=:day AND instrument IN ('STF','FUTSTK') AND expiry>=:day
        ORDER BY symbol,expiry
        ) SELECT a.*,p.close previous_close,p.oi previous_oi FROM current a
        LEFT JOIN india.fo_oi p ON p.symbol=a.symbol AND p.expiry=a.expiry
        AND p.date=:previous AND p.instrument IN ('STF','FUTSTK')"""),
        {"day": fo_date, "previous": prev_fo}).mappings().all()
    positioned = []
    for r in futures:
        valid = r["close"] and r["previous_close"] and r["oi"] is not None and r["previous_oi"] and r["previous_oi"]>0
        price = round((float(r["close"])/float(r["previous_close"])-1)*100, 3) if valid else None
        oi = round((float(r["oi"])/float(r["previous_oi"])-1)*100, 3) if valid else None
        positioned.append({"symbol": r["symbol"], "expiry": r["expiry"], "as_of": fo_date,
            "previous_session": prev_fo, "price_change_pct": price, "oi_change_pct": oi,
            "group": _positioning(price, oi, DEFAULT_FNO_CONTEXT_CONFIG).value if valid else "UNAVAILABLE",
            "rollover_window": (r["expiry"]-fo_date).days <= 7 if fo_date else None})
    result["fno"] = positioned
    from app.services.home_closing import closing_options
    option_rows = db.execute(text("""SELECT symbol,expiry,strike,option_type,close,oi,chg_oi
        FROM india.fo_oi WHERE date=:day AND instrument IN ('IDO','OPTIDX')
        AND symbol IN ('NIFTY','BANKNIFTY') AND expiry>=:day ORDER BY symbol,expiry,strike"""), {"day":fo_date}).mappings().all()
    result["closing_options"] = closing_options(fo_date, option_rows)
    result["fno_basis"] = "Completed sessions, same stock-futures expiry; shared Research V2 materiality thresholds; options excluded"
    gcd_day = (result.get("gcd") or {}).get("as_of_date")
    result["gcd_candidates"] = [dict(r) for r in db.execute(text("""SELECT symbol,stage,days_to_window,
        payload FROM india.gcd_cycle_radar_candidates WHERE as_of_date=:day
        AND days_to_window BETWEEN 0 AND 14 ORDER BY priority DESC LIMIT 12"""), {"day": gcd_day}).mappings().all()]
    month = datetime.now(INDIA_TIME).month
    months = [(month+i-1)%12+1 for i in range(3)]
    # Use stored completed monthly returns only; never the current partial month.
    seas = db.execute(text("""SELECT m.symbol,m.month,avg(m.ret_pct) average,
        percentile_cont(0.5) WITHIN GROUP(ORDER BY m.ret_pct) median,
        count(*) years,100.0*count(*) FILTER(WHERE m.ret_pct>0)/count(*) win_rate
        FROM india.monthly_returns m JOIN (SELECT symbol FROM india.prices WHERE date=:day
        AND close>=20 AND close*volume>=10000000 ORDER BY close*volume DESC LIMIT 120) liquid USING(symbol)
        WHERE m.month=ANY(:months) AND m.ret_pct IS NOT NULL AND (m.year,m.month)<(:year,:month)
        GROUP BY m.symbol,m.month"""), {"day": day,"months":months,"year":datetime.now(INDIA_TIME).year,"month":month}).mappings().all()
    by_sym = defaultdict(list)
    for r in seas: by_sym[r["symbol"]].append(dict(r))
    ranked = sorted(by_sym, key=lambda s: next((float(r["average"]) for r in by_sym[s] if r["month"]==month), -999), reverse=True)
    result["seasonality"] = {"months":months,"stocks":[{"symbol":s,"months":by_sym[s]} for s in ranked[:10]],
        "scope":"Display subset: top current-month averages among 120 current-turnover/price-qualified stocks; not the full planner or 20D liquidity gate"}
    result["participation"] = [dict(r) for r in db.execute(text("""SELECT symbol,date,deliv_state,obv_trend
        FROM india.scan_hub_symbol_context WHERE date=:day ORDER BY symbol LIMIT 250"""), {"day":day}).mappings().all()]
    result["scanner_matches"] = [dict(r) for r in db.execute(text("""WITH ranked AS (
        SELECT run_id,scanner_id,as_of_date,row_number() OVER(PARTITION BY scanner_id ORDER BY as_of_date DESC,run_id DESC) rn
        FROM india.scanner_runs WHERE status='COMPLETE' AND run_kind='native_engine'
        AND scanner_id IN ('native_08_daily_breakout','native_03_vcp_daily')
        ) SELECT m.symbol,now.scanner_id,now.as_of_date,old.as_of_date previous_session
        FROM ranked now JOIN ranked old ON old.scanner_id=now.scanner_id AND old.rn=2
        JOIN india.scanner_memberships m ON m.run_id=now.run_id
        WHERE now.rn=1 AND NOT EXISTS(SELECT 1 FROM india.scanner_memberships p WHERE p.run_id=old.run_id AND p.symbol=m.symbol)
        ORDER BY now.scanner_id,m.symbol LIMIT 24""")).mappings().all()]
    result["summary"] = (f"Completed cash session {day}: {result['breadth']['advances']} advancing and "
        f"{result['breadth']['declines']} declining in {len(eligible)} comparable stored stocks. "
        "Global/commodity snapshots and dated institutional cash flow are separate context, not a trade prediction.")
    result["gaps"] = ["Official index weights unavailable: gainers/losers are not weighted contributors",
        "Live international news coverage/consensus forecasts require an approved feed"]
    if gcd_day != day: result["gaps"].append("GCD Radar batch is behind the current cash session")
    if any(r["status"]=="STALE" for r in indices): result["gaps"].append("Some official index closes are behind cash data")
    return result


def index_members(index_name: str):
    """Reuse existing participation/OBV/Delivery computation, with explicit dates."""
    data = deepcopy(get_index_constituents(index_name))
    from app.engines.research.seasonality import _load_candidate_price_context, _load_gcd_context
    symbols = [r["symbol"] for r in data.get("stocks", [])]
    flow, cycles = _load_candidate_price_context(symbols), _load_gcd_context(symbols)
    from app.db.base import SessionLocal
    with SessionLocal() as db:
        benchmark = db.execute(text("""SELECT date,value FROM india.index_value_history
            WHERE index_name='Nifty 50' AND source='NIFTY_INDICES_OFFICIAL'
            ORDER BY date DESC LIMIT 2""")).mappings().all()
    nifty_change = ((float(benchmark[0]['value'])/float(benchmark[1]['value'])-1)*100
        if len(benchmark)==2 and benchmark[1]['value'] else None)
    for row in data.get("stocks", []):
        row["current_context"] = flow.get(row["symbol"], {})
        row["gcd"] = cycles.get(row["symbol"], {})
        price = row['current_context'].get('price',{})
        row['vs_nifty_pp'] = (round(float(price['change_pct'])-nifty_change,3)
            if benchmark and price.get('data_as_of')==benchmark[0]['date'].isoformat()
            and price.get('change_pct') is not None and nifty_change is not None else None)
    data["ranking_scope"] = "Top price gainers/losers, not weighted index contribution"
    data["membership_scope"] = "Current locally stored members; verify official membership coverage in Indices"
    return data
