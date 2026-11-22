"""Pure delivery arithmetic shared by legacy and current research engines.

Percentage is a ratio of share totals. Missing regular exchange slots remain
holes; exact NSE shares take precedence over percentage-derived estimates.
"""
from functools import lru_cache
from types import SimpleNamespace
import numpy as np
import pandas as pd
from app.domains.technical_screener.delivery import (
    _deliverable_quantity, weighted_delivery_average, delivery_regime,
    comparable_delivery_regime,
)
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.research_v2.calendar import SessionKind


@lru_cache(maxsize=32)
def _regular_dates(year):
    try:
        return tuple(s.trading_date for s in build_nse_capital_market_calendar(year).sessions if s.kind == SessionKind.REGULAR)
    except ValueError:
        return ()


def dated_delivery_frame(frame):
    """Expand known exchange calendars without manufacturing price observations."""
    result = frame.copy()
    date_column = 'DATE' if 'DATE' in result else 'date' if 'date' in result else None
    if date_column is None or result.empty:
        return result.reset_index(drop=True)
    result['DATE'] = pd.to_datetime(result[date_column], errors='coerce')
    result = result.dropna(subset=['DATE']).sort_values('DATE').drop_duplicates('DATE',keep='last')
    if result.empty:
        return result.reset_index(drop=True)
    start,end = result.DATE.min().date(),result.DATE.max().date()
    known_dates = {d for year in range(start.year,end.year+1) for d in _regular_dates(year) if start <= d <= end}
    supported_years = {year for year in range(start.year,end.year+1) if _regular_dates(year)}
    # Older years with no verified calendar retain their dated observations;
    # current-year gaps are explicitly expanded. Never invent weekday holidays.
    retained = {d.date() for d in result.DATE if d.year not in supported_years}
    index = pd.to_datetime(sorted(known_dates | retained))
    return result.set_index('DATE').reindex(index).rename_axis('DATE').reset_index()


def delivery_rows(frame):
    return [SimpleNamespace(volume=row.get('volume'),deliv_pct=row.get('deliv_pct'),
        deliv_qty=row.get('deliv_qty'),series=row.get('series')) for row in frame.to_dict('records')]


def weighted_frame_average(frame, window=None, *, regular=True):
    values = dated_delivery_frame(frame) if regular else frame
    rows = delivery_rows(values)
    count = len(rows) if window is None else window
    if not count:
        return None
    value = weighted_delivery_average(rows, count)
    return float(value) if value is not None else None


def percentage_signal_allowed(frame, window=21, *, regular=True):
    values = (dated_delivery_frame(frame) if regular else frame).tail(window)
    rows = delivery_rows(values)
    return bool(rows) and delivery_regime(rows[-1]) != 'T2T' and not ("series" in values and delivery_regime(rows[-1]) == "UNKNOWN") and comparable_delivery_regime(rows)


def quantity_series(frame):
    values = [_deliverable_quantity(row)[0] for row in delivery_rows(frame)]
    return pd.Series([float(v) if v is not None else np.nan for v in values],index=frame.index,dtype=float)


def rolling_delivery_baseline(frame, window=20, *, exclude_latest=True):
    """Walk-forward weighted baseline, aligned to the supplied dated rows."""
    dated = dated_delivery_frame(frame)
    quantity = quantity_series(dated)
    volume = pd.to_numeric(dated['volume'],errors='coerce').where(quantity.notna())
    if exclude_latest:
        quantity,volume = quantity.shift(1),volume.shift(1)
    baseline = quantity.rolling(window,min_periods=window).sum()*100/volume.rolling(window,min_periods=window).sum().replace(0,np.nan)
    rows = delivery_rows(dated)
    for index in range(len(dated)):
        first = index-window if exclude_latest else index-window+1
        last = index+1
        scope = rows[max(0,first):last]
        if delivery_regime(rows[index]) == 'T2T' or not comparable_delivery_regime(scope):
            baseline.iloc[index] = np.nan
    if 'DATE' not in frame and 'date' not in frame:
        return pd.Series(baseline.to_numpy(),index=frame.index)
    source_dates = pd.to_datetime(frame['DATE'] if 'DATE' in frame else frame['date'])
    lookup = pd.Series(baseline.to_numpy(),index=pd.DatetimeIndex(dated['DATE']))
    return pd.Series(lookup.reindex(source_dates).to_numpy(),index=frame.index)
