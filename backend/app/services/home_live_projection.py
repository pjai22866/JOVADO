"""Current-session Home projections of one shared Upstox quote acquisition.

Daily change is against each provider quote's previous close. No historical
close is substituted when a current quote or membership is missing.
"""
from collections import defaultdict
from datetime import datetime

from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_market_sources import number
from app.services.market_data_freshness import INDIA_TIME

MAX_QUOTE_AGE_SECONDS = 300
MAX_ALIGNMENT_SECONDS = 120


def valid_quote(raw, now):
    price, change = number(raw.get('last_price')), number(raw.get('net_change'))
    stamp = quote_timestamp(raw.get('last_trade_time'))
    if (price is None or price <= 0 or change is None or price-change <= 0 or not stamp
        or stamp > now or stamp.astimezone(INDIA_TIME).date()!=now.astimezone(INDIA_TIME).date()
        or (now-stamp).total_seconds()>MAX_QUOTE_AGE_SECONDS):
        return None
    return price, round(change/(price-change)*100,3), stamp


def aligned(left, right):
    a,b=quote_timestamp(left.get('as_of')),quote_timestamp(right.get('as_of'))
    return bool(a and b and a.astimezone(INDIA_TIME).date()==b.astimezone(INDIA_TIME).date()
        and abs((a-b).total_seconds())<=MAX_ALIGNMENT_SECONDS)


def _health(ready):
    return {'colour':'GREEN' if ready else 'RED','label':'Updated' if ready else 'Missing',
        'code':'UPDATED' if ready else 'MISSING',
        'detail':'Recent current-session provider snapshot; not a synchronised exchange tick feed' if ready
            else 'No valid current-session quote; prior closes are not substituted'}


def project_quotes(stock_meta, index_meta, membership, quotes, now):
    """Pure projection; all metadata and raw quotes supplied by caller."""
    indices=[]
    for meta in index_meta:
        raw=quotes.get(meta.get('upstox_instrument_key'),{})
        parsed=valid_quote(raw,now)
        row={'name':meta['index_name'],'category':meta.get('category'),'price':None,'change_pct':None,
            'status':'UNAVAILABLE','as_of':None,'provider':'UPSTOX','series':[], 'health':_health(False)}
        if parsed:
            row.update(day_open=number((raw.get('ohlc') or {}).get('open')),day_high=number((raw.get('ohlc') or {}).get('high')),day_low=number((raw.get('ohlc') or {}).get('low')),price=parsed[0],change_pct=parsed[1],as_of=parsed[2].isoformat(),status='SNAPSHOT',health=_health(True))
        indices.append(row)
    benchmark=next((r for r in indices if r['name']=='Nifty 50' and r['status']=='SNAPSHOT'),None)
    index_by_name={r['name']:r for r in indices}
    sector_names={r['index_name'] for r in index_meta if r.get('category')=='Sector'}
    names_by_symbol=defaultdict(list)
    members_by_index=defaultdict(set)
    for row in membership:
        members_by_index[row['index_name']].add(row['symbol'])
        if row['index_name'] in sector_names:
            names_by_symbol[row['symbol']].append(row['index_name'])
    stocks=[]
    for meta in stock_meta:
        raw=quotes.get(meta.get('upstox_instrument_key'),{})
        parsed=valid_quote(raw,now)
        if not parsed:
            continue
        price,change,stamp=parsed
        volume=number(raw.get('volume'))
        volume_stamp=quote_timestamp(raw.get('_volume_as_of') or raw.get('timestamp') or raw.get('last_trade_time'))
        if volume_stamp and not 0<=(now-volume_stamp).total_seconds()<=120:volume=None
        volume=volume if volume is not None and volume>=0 else None
        average=number(raw.get('average_price'))
        average_stamp=quote_timestamp(raw.get('_vwap_as_of') or raw.get('timestamp') or raw.get('last_trade_time'))
        if not average_stamp or not 0<=(now-average_stamp).total_seconds()<=120:average=None
        average=average if average is not None and average>0 else None
        row={'symbol':meta['symbol'],'price':price,'close':price,'change_pct':change,'chg_pct':change,
            'as_of':stamp.isoformat(),'quote_as_of':stamp.isoformat(),'sector':meta.get('sector'),
            'industry':meta.get('industry'),'provider':'UPSTOX','status':'SNAPSHOT','health':_health(True),
            'volume_as_of':volume_stamp.isoformat() if volume_stamp else None,
            'previous_close':price-number(raw.get('net_change')),'volume':volume,'turnover_proxy':round(price*volume,2) if volume is not None else None,
            'vwap':average,'above_vwap':price>=average if average else None,
            'day_open':number((raw.get('ohlc') or {}).get('open')),
            'day_high':number((raw.get('ohlc') or {}).get('high')),
            'day_low':number((raw.get('ohlc') or {}).get('low')),
            'vs_nifty_pp':None,'vs_sector_pp':None,'sector_index':None,
            'sector_indices':sorted(set(names_by_symbol[meta['symbol']]))}
        if benchmark and aligned(row,benchmark):
            row['vs_nifty_pp']=round(change-benchmark['change_pct'],3)
        # A stock may belong to multiple overlapping sector indices. Do not
        # invent one industry benchmark or silently pick the best-performing.
        if len(row['sector_indices'])==1:
            sector=index_by_name.get(row['sector_indices'][0])
            if sector and sector['status']=='SNAPSHOT' and aligned(row,sector):
                row.update(sector_index=sector['name'],vs_sector_pp=round(change-sector['change_pct'],3))
        stocks.append(row)
    stocks.sort(key=lambda r:r['symbol'])
    stocks_by_symbol={r['symbol']:r for r in stocks}
    sectors=[]
    for name in sorted(sector_names):
        quote=index_by_name[name]
        if quote['status']!='SNAPSHOT' or not benchmark or not aligned(quote,benchmark):
            continue
        # A recent stock price can still be too far behind its sector quote
        # for a defensible current comparison. Keep the same alignment gate
        # for the member ranking that is used for the sector/Nifty read.
        members=[stocks_by_symbol[s] for s in sorted(members_by_index[name])
            if s in stocks_by_symbol and aligned(stocks_by_symbol[s],quote)
            and aligned(stocks_by_symbol[s],benchmark)]
        sorted_members=sorted(members,key=lambda r:r['change_pct'],reverse=True)
        relative=round(quote['change_pct']-benchmark['change_pct'],3)
        sectors.append({'index_name':name,'price':quote['price'],'change_pct':quote['change_pct'],
            'relative_move_pct':relative,'outperformance_pct':relative,'as_of':quote['as_of'],
            'leaders':sorted_members[:3], 'draggers':list(reversed(sorted_members[-3:])),
            'member_covered':len(members),'member_total':len(members_by_index[name]),
            'advances':sum(r['change_pct']>0 for r in members),'declines':sum(r['change_pct']<0 for r in members),
            'above_vwap':sum(r.get('above_vwap') is True for r in members),'vwap_covered':sum(r.get('above_vwap') is not None for r in members)})
    sectors.sort(key=lambda r:r['relative_move_pct'],reverse=True)
    return {'indices':indices,'stocks':stocks,'stock_map':stocks_by_symbol,
        'heatmap':sorted((r for r in stocks if r['turnover_proxy'] is not None),
            key=lambda r:(-r['turnover_proxy'],r['symbol']))[:36],
        'sectors':{'benchmark_name':'Nifty 50','benchmark_change_pct':benchmark['change_pct'] if benchmark else None,
            'as_of':benchmark['as_of'] if benchmark else None,'all':sectors,
            'leaders':[r for r in sectors if r['relative_move_pct']>0],
            'laggards':sorted((r for r in sectors if r['relative_move_pct']<0),key=lambda r:r['relative_move_pct']),
            'scope':'Current-session percentage-point difference vs Nifty, same provider previous-close basis; quote times within two minutes. Member ranks are price moves, not weighted index contributions.'},
        'heatmap_scope':'Top 36 current-quote stocks by last price × current cumulative volume, an estimated traded-value proxy, not actual exchange turnover.',
        'membership_scope':'Current locally stored index membership; not historical constituents or an independently audited live membership feed.'}


def select_members(snapshot,index_name,membership):
    members=sorted({r['symbol'] for r in membership if r['index_name']==index_name})
    index=next((r for r in snapshot.get('indices',[]) if r['name']==index_name),None)
    valid=bool(snapshot.get('usable') and index and index.get('status')=='SNAPSHOT')
    stocks=[snapshot['stock_map'][s] for s in members
        if s in snapshot.get('stock_map',{}) and aligned(snapshot['stock_map'][s],index)] if valid else []
    descending=not index or (index.get('change_pct') or 0)>=0
    stocks.sort(key=lambda r:r['change_pct'],reverse=descending)
    return {'index_name':index_name,'stocks':stocks,'covered':len(stocks),'constituent_count':len(members),
        'as_of':snapshot.get('as_of'),'usable':valid and bool(stocks),
        'reason':None if valid and stocks else 'Current member quotes or locally mapped membership unavailable',
        'scope':'Current stored members ranked by current-session price change, with member/index quote times within two minutes; not weighted index contribution. No EOD quote fallback.',
        'membership_scope':snapshot.get('membership_scope')}
