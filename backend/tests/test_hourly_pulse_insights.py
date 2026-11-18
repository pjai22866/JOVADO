from datetime import datetime, timedelta

from app.services.hourly_pulse_insights import alerts, chain_totals, bias, active_futures
from app.services.hourly_pulse_futures import current_contracts, parse_quotes
from app.services.market_data_freshness import INDIA_TIME
from app.services.hourly_pulse_evidence import _day_participation
from app.services.hourly_pulse import futures_changes
from types import SimpleNamespace


def test_alerts_include_both_strike_shifts_both_pcr_crossings_and_positions():
    before={"support_strike":25000,"resistance_strike":25200,"pcr":.7}
    after={"support_strike":24900,"resistance_strike":25300,"pcr":1.3}
    report={"option_hour":{"Nifty 50":{"previous":before,"latest":after}},
            "breadth":{"Nifty 50":{"matched":40,"previous":{"up":25,"down":15},"latest":{"up":12,"down":28}}},
            "index":{"India VIX":{"move":5.01}},
            "futures":{"a":{"name":"NIFTY","previous_position":"Short buildup","position":"Long unwinding"}}}
    rows=alerts(report)
    assert [r["kind"] for r in rows].count("pcr")==2
    assert next(r for r in rows if r["kind"]=="support_strike")["color"]=="down"
    assert next(r for r in rows if r["kind"]=="resistance_strike")["color"]=="up"
    assert {r["kind"] for r in rows}>={"breadth","vix","futures"}
    assert not alerts({})


def test_max_pain_uses_payout_not_largest_oi_and_validates_legs():
    chain={"strikes":{"90":[10,2],"100":[2,10],"110":[1,1]},"spot":101,"expiry":"2026-11-23"}
    out=chain_totals(chain)
    payouts={s:sum(legs[0]*max(s-float(k),0)+legs[1]*max(float(k)-s,0) for k,legs in chain["strikes"].items())
             for s in (90,100,110)}
    assert out["max_pain"]==min(payouts,key=payouts.get)
    assert out["atm"]==100
    assert out["pain_distance"]==101-out["max_pain"]
    assert chain_totals({"strikes":{"100":[None,3]}}) is None


def test_contract_selection_keeps_expiry_day_then_rolls_to_next_month():
    now=datetime(2026,11,23,10,tzinfo=INDIA_TIME)
    def item(name,expiry,key,kind="EQUITY"):
        return {"segment":"NSE_FO","instrument_type":"FUT","underlying_symbol":name,"underlying_type":kind,
                "expiry":datetime.fromisoformat(expiry).replace(tzinfo=INDIA_TIME).timestamp()*1000,"instrument_key":key}
    records=[item("TEST","2026-11-23","NSE_FO|1"),item("TEST","2026-12-28","NSE_FO|2"),
             item("NIFTY","2026-11-23","NSE_FO|3","INDEX")]
    assert set(current_contracts(now,records))=={"NSE_FO|1"}
    assert set(current_contracts(now+timedelta(days=1),records))=={"NSE_FO|2"}


def test_quote_mapping_rejects_outer_label_as_identity_stale_and_duplicates():
    now=datetime(2026,11,18,11,15,tzinfo=INDIA_TIME)
    contracts={"NSE_FO|1":{"name":"TEST","expiry":"2026-11-23"}}
    raw={"instrument_token":"NSE_FO|1","last_price":101,"oi":20000,"volume":10000,"timestamp":now.isoformat()}
    assert parse_quotes({"NSE_FO:TEST26NOVFUT":raw},contracts,now)["NSE_FO|1"]["volume"]==10000
    assert not parse_quotes({"NSE_FO|1":{**raw,"instrument_token":"wrong"}},contracts,now)
    assert not parse_quotes({"a":raw,"b":raw},contracts,now)
    assert not parse_quotes({"a":{**raw,"timestamp":(now-timedelta(minutes=3)).isoformat()}},contracts,now)


def test_volume_and_day_breadth_use_actual_complete_slots():
    opened=datetime(2026,11,18,9,15,tzinfo=INDIA_TIME)
    hour=timedelta(hours=1)
    full={"A":{opened:SimpleNamespace(open=100,close=110,volume=10),
               opened+hour:SimpleNamespace(open=110,close=105,volume=20)},
          "B":{opened+hour:SimpleNamespace(open=100,close=103,volume=30)}}
    day,volume=_day_participation(full,{"A","B"},[opened,opened+hour])
    assert day["latest"]=={"up":1,"down":0,"flat":0}
    assert day["matched"]==1
    assert volume["up"]==30 and volume["down"]==20 and volume["covered"]==2


def test_futures_filters_require_real_hourly_volume_and_no_volume_reset():
    a={"x":{"name":"TEST","expiry":"2026-11-23","price":100,"oi":20000,"volume":1000}}
    b={"x":{"name":"TEST","expiry":"2026-11-23","price":101,"oi":20500,"volume":4000}}
    report={"futures":futures_changes(a,b)}
    assert len(active_futures(report))==1
    assert report["futures"]["x"]["hour_volume"]==3000
    b["x"]["volume"]=900
    assert not active_futures({"futures":futures_changes(a,b)})
    assert bias({})["label"]=="Neutral"
    assert bias({})["factors"]==0


def test_current_master_scope_does_not_depend_on_previous_daily_import(monkeypatch):
    from app.services import hourly_pulse
    now=datetime(2026,11,23,15,tzinfo=INDIA_TIME)
    expiry=now.replace(hour=0).timestamp()*1000
    master=[{"segment":"NSE_FO","instrument_type":"FUT","underlying_symbol":name,
             "underlying_type":kind,"expiry":expiry,"instrument_key":key}
            for name,kind,key in (("TEST","EQUITY","NSE_FO|1"),("NIFTY","INDEX","NSE_FO|2"))]
    monkeypatch.setattr(hourly_pulse,"_master",lambda _:master)
    monkeypatch.setattr("app.services.hourly_pulse_futures._master",lambda _:master)
    # No database methods: current scope must still include both contracts on expiry day.
    assert set(hourly_pulse._contracts(object(),None,now))=={"NSE_FO|1","NSE_FO|2"}
