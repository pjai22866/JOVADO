"""Bounded actual intraday observations; never interpolate missing market history."""
from datetime import datetime


def movement_view(history, indices, sectors):
    def points(name):
        return [r[name] for r in history if name in r]

    def change(name, current, minutes):
        samples = points(name)
        stamp = datetime.fromisoformat(current['as_of'])
        eligible = [p for p in samples if minutes*60 <= (stamp-datetime.fromisoformat(p['as_of'])).total_seconds() <= minutes*60+60]
        if not eligible or not current.get('price'):
            return None
        old = eligible[-1]
        return round((current['price']/old['price']-1)*100, 3) if old['price'] > 0 else None

    return {'series': [{'name': name, 'points': points(name)[-240:]} for name in ('Nifty 50', 'Nifty Bank')],
        'sectors': [{'name': s['index_name'], 'move_5m': change(s['index_name'],s,5),
                     'move_15m': change(s['index_name'],s,15)} for s in sectors],
        'scope': 'Actual observed quotes; saved current-session samples are restored after restart. Charts show up to 240 observations. 5/15m uses a reference at most 60s older than the requested interval; gaps stay unavailable. History resets for a new session.'}


def append_observation(history, projection):
    row={r['name']: {'as_of':r['as_of'],'price':r['price']} for r in projection['indices'] if r.get('price') and r.get('as_of')}
    # Retain one acquisition per point; unchanged quote timestamps do not invent ticks.
    if row and (not history or row != history[-1]):
        history.append(row)
    return history[-1500:]
