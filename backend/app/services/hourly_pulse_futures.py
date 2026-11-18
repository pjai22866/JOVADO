"""Provider-confirmed current stock-futures identities and bounded quote batches."""
from datetime import datetime
from itertools import batched
import logging
from time import sleep

import httpx

from app.engines.data.upstox.quotes import QUOTES_URL, quote_timestamp
from app.services.home_market_sources import _master, number
from app.services.market_data_freshness import INDIA_TIME
from app.services import hourly_pulse_config as config

log=logging.getLogger(__name__)


def current_contracts(now, records=None):
    """Choose nearest unexpired equity futures per symbol, including expiry day."""
    selected={}
    for row in records if records is not None else _master("NSE"):
        name=row.get("underlying_symbol")
        expiry=number(row.get("expiry"))
        if (row.get("segment")!="NSE_FO" or row.get("instrument_type")!="FUT"
            or not name or name in config.INDEX_FUTURE_NAMES
            or row.get("underlying_type")!="EQUITY" or not expiry):
            continue
        day=datetime.fromtimestamp(expiry/1000,INDIA_TIME).date()
        key=row.get("instrument_key")
        if day<now.astimezone(INDIA_TIME).date() or not isinstance(key,str) or not key.startswith("NSE_FO|"):
            continue
        if name not in selected or day<selected[name]["day"]:
            selected[name]={"day":day,"key":key}
    return {value["key"]:{"name":name,"expiry":value["day"].isoformat()} for name,value in selected.items()}


def parse_quotes(data, contracts, observed):
    """Response-map labels are ignored; instrument_token is the identity."""
    result={}
    duplicates=set()
    if not isinstance(data,dict):
        return result
    for raw in data.values():
        if not isinstance(raw,dict):
            continue
        key=raw.get("instrument_token")
        if key not in contracts:
            continue
        stamp=quote_timestamp(raw.get("last_trade_time") or raw.get("timestamp"))
        price,oi,volume=(number(raw.get(k)) for k in ("last_price","oi","volume"))
        if (not stamp or not 0<=(observed-stamp).total_seconds()<=config.QUOTE_MAX_AGE_SECONDS
            or stamp.astimezone(INDIA_TIME).date()!=observed.astimezone(INDIA_TIME).date()
            or price is None or price<=0 or oi is None or oi<0 or volume is None or volume<0):
            continue
        if key in result:
            duplicates.add(key)
        result[key]={**contracts[key],"price":price,"oi":oi,"volume":volume,"stamp":stamp.isoformat()}
    return {key:row for key,row in result.items() if key not in duplicates}


def fetch_futures(headers, contracts):
    result={}
    batches=list(batched(contracts,config.QUOTE_BATCH_SIZE))
    with httpx.Client(headers=headers,timeout=5) as client:
        for i,keys in enumerate(batches):
            if i:
                sleep(config.QUOTE_BATCH_PAUSE_SECONDS)
            response = None
            try:
                response=client.get(QUOTES_URL,params={"instrument_key":",".join(keys)})
                response.raise_for_status()
                raw=response.json().get("data")
                result.update(parse_quotes(raw,contracts,datetime.now(INDIA_TIME)))
            except (httpx.HTTPError,ValueError,TypeError):
                log.warning("Hourly futures batch unavailable (%s of %s)",i+1,len(batches))
                # A rate-limited provider is left for the next scheduled capture.
                if response is not None and response.status_code==429:
                    break
    return result
