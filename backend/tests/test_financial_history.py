from copy import deepcopy
from datetime import date
import os
import pytest
from sqlalchemy import text
from app.engines.research import financial_history as history


def statement(periods, **metrics):
    return {'periods': periods, 'rows': [{'label': label.replace('_',' '), 'values': values} for label, values in metrics.items()]}


def test_coverage_detects_missing_quarter_and_null_annual_metrics():
    data = {'quarterly_income': statement(['2026-09-30','2026-03-31'], Total_Revenue=[100,80], Net_Income=[10,8]), 'annual_income': statement(['2026-03-31','2025-03-31','2024-03-31','2023-03-31','2022-03-31'], Total_Revenue=[100,90,80,70,None], Net_Income=[10,9,8,7,None])}
    result = history.coverage(data, date(2026,10,29))
    assert result['status'] == 'PARTIAL'
    assert '2026-06-30' in result['streams']['quarterly_income']['missing_periods']
    assert '2022-03-31' in result['streams']['annual_income']['missing_periods']
    assert result['streams']['quarterly_cash']['target_periods'] is None


def test_complete_requires_all_four_streams_and_real_zero_is_valid():
    annual = [f'{year}-03-31' for year in range(2026,2021,-1)]
    quarters = [f'{year}-{month:02d}-{31 if month in (3,12) else 30}' for year in range(2026,2020,-1) for month in (12,9,6,3) if f'{year}-{month:02d}' <= '2026-09'][:20]
    data = {'annual_income': statement(annual, Total_Revenue=[100]*5, Net_Income=[0]*5), 'annual_balance': statement(annual, Total_Assets=[100]*5, Stockholders_Equity=[50]*5), 'annual_cash': statement(annual, Operating_Cash_Flow=[0]*5), 'quarterly_income': statement(quarters, Total_Revenue=[25]*20, Net_Income=[0]*20)}
    assert history.coverage(data,date(2026,10,29))['status'] == 'COMPLETE'
    data['annual_cash']['rows'][0]['values'][2] = None
    assert history.coverage(data,date(2026,10,29))['status'] == 'PARTIAL'


@pytest.mark.parametrize('symbol',['../TCS','TCS/../../','..','', 'TCS NS'])
def test_unsafe_symbols_rejected(symbol):
    with pytest.raises(ValueError): history.safe_symbol(symbol)


@pytest.mark.skipif(os.getenv('JOVADO_FINANCIAL_INTEGRATION_TESTS') != '1', reason='Explicit local PostgreSQL integration run only')
def test_durable_versions_keep_old_periods_null_does_not_erase_and_basis_is_separate(tmp_path, monkeypatch):
    monkeypatch.setenv('JOVADO_FINANCIAL_DATA_DIR',str(tmp_path))
    symbol='ZZFINHISTORYTEST'
    def payload(at, periods, values):
        return {'symbol':symbol,'source':'Integration test','retrieved_at':at,'currency':'INR','statements':{'annual_income':statement(periods,Total_Revenue=values,Net_Income=[0]*len(periods))}}
    try:
        history.save_capture(payload('2026-10-29T01:00:00+00:00',['2026-03-31','2025-03-31'],[100,80]))
        history.save_capture(payload('2026-10-29T02:00:00+00:00',['2026-03-31'],[None]))
        saved=history.load_history(symbol,source='Integration test')
        assert saved['statements']['annual_income']['periods'] == ['2026-03-31','2025-03-31']
        assert next(r for r in saved['statements']['annual_income']['rows'] if r['label']=='Total Revenue')['values'] == [100,80]
        history.save_capture(payload('2026-10-29T03:00:00+00:00',['2026-03-31'],[110]))
        history.save_capture(payload('2026-10-29T04:00:00+00:00',['2026-03-31'],[999]),basis='STANDALONE')
        saved=history.load_history(symbol,source='Integration test')
        assert next(r for r in saved['statements']['annual_income']['rows'] if r['label']=='Total Revenue')['values'][0] == 110
        with history.engine.connect() as conn:
            versions=conn.execute(text('SELECT count(*) FROM india.financial_statement_versions WHERE symbol=:s'),{'s':symbol}).scalar()
        assert versions == 4
        assert len(list(tmp_path.rglob('*.json'))) == 4
    finally:
        with history.engine.begin() as conn:
            conn.execute(text('DELETE FROM india.financial_statement_versions WHERE symbol=:s'),{'s':symbol})
            conn.execute(text('DELETE FROM india.financial_source_captures WHERE symbol=:s'),{'s':symbol})


def test_worker_distinguishes_absent_statements_from_source_outage():
    from app.engines.data.jobs.refresh_financial_history import collection_result
    absent=collection_result({'status':'UNAVAILABLE','source_outcome':'NO_STATEMENTS'},None)
    assert absent[0] == 'UNAVAILABLE' and absent[3] is False and absent[4] == 720
    temporary=collection_result({'status':'UNAVAILABLE','source_outcome':'TEMPORARY_ERROR'},None)
    assert temporary[0] == 'RETRY' and temporary[3] is True
    mismatch=collection_result({'status':'UNAVAILABLE','source_outcome':'IDENTITY_MISMATCH'},None)
    assert mismatch[0] == 'IDENTITY_REVIEW' and mismatch[3] is False


def test_import_unit_conversion_does_not_scale_eps_and_preserves_zero():
    from app.engines.data.jobs.import_financial_report import normalize_reviewed_values
    payload={'symbol':'TCS','currency':'INR','reported_on':'2026-04-09','statements':{'annual_income':{'periods':['2026-03-31'],'rows':[
        {'label':'Total Revenue','unit':'INR_CRORE','values':[267021]},
        {'label':'Net Income','unit':'INR_LAKH','values':[0]},
        {'label':'Diluted EPS','unit':'INR_PER_SHARE','values':[136.01]}]}}}
    normalized=normalize_reviewed_values(payload,'TCS')
    rows=normalized['statements']['annual_income']['rows']
    assert [r['values'] for r in rows] == [[2670210000000],[0],[136.01]]
    assert payload['statements']['annual_income']['rows'][0]['values'] == [267021]
    assert rows[0]['original_values'] == [267021] and rows[0]['unit'] == 'INR'
    for bad in [True,float('nan'),float('inf'),'123']:
        broken=deepcopy(payload);broken['statements']['annual_income']['rows'][0]['values']=[bad]
        with pytest.raises(ValueError): normalize_reviewed_values(broken,'TCS')
    broken=deepcopy(payload);del broken['statements']['annual_income']['rows'][0]['unit']
    with pytest.raises(ValueError): normalize_reviewed_values(broken,'TCS')


@pytest.mark.skipif(os.getenv('JOVADO_FINANCIAL_INTEGRATION_TESTS') != '1', reason='Explicit local PostgreSQL integration run only')
def test_older_report_download_cannot_replace_newer_restated_figures(tmp_path,monkeypatch):
    monkeypatch.setenv('JOVADO_FINANCIAL_DATA_DIR',str(tmp_path))
    symbol='ZZFINREPORTTEST'
    def record(retrieved,reported,value):
        return {'symbol':symbol,'source':'Reviewed reports test','currency':'INR','retrieved_at':retrieved,'reported_on':reported,'source_url':'https://example.org/report.pdf','accounting_standard':'IND_AS','statements':{'annual_income':statement(['2025-03-31'],Total_Revenue=[value],Net_Income=[0])}}
    try:
        history.save_capture(record('2026-10-29T01:00:00+00:00','2026-04-09',110),basis='CONSOLIDATED')
        history.save_capture(record('2026-10-29T02:00:00+00:00','2025-04-09',100),basis='CONSOLIDATED')
        # Re-observing identical values from an older publication must not lose latest provenance.
        history.save_capture(record('2026-10-29T03:00:00+00:00','2025-04-09',110),basis='CONSOLIDATED')
        sources=history.list_history_sources(symbol)
        assert len(sources)==1
        selected=history.load_selected_history(symbol,sources[0]['id'])
        row=next(r for r in selected['statements']['annual_income']['rows'] if r['label']=='Total Revenue')
        assert row['values']==[110]
        assert selected['provenance'][0]['reported_on']=='2026-04-09'
        assert history.load_selected_history('TCS',sources[0]['id']) is None
    finally:
        with history.engine.begin() as conn:
            conn.execute(text('DELETE FROM india.financial_statement_versions WHERE symbol=:s'),{'s':symbol})
            conn.execute(text('DELETE FROM india.financial_source_captures WHERE symbol=:s'),{'s':symbol})


def test_saved_imported_units_are_exposed_without_changing_stored_values(monkeypatch):
    from datetime import datetime, UTC
    from types import SimpleNamespace
    record={'section':'annual_income','period_end':date(2026,3,31),'metrics':{'Total Revenue':2670210000000,'Diluted EPS':136.01},'last_seen':datetime(2026,10,29,tzinfo=UTC),'source_url':'https://example.org/report.pdf','report_sha256':'test','accounting_standard':'IND_AS','reported_on':'2026-04-09','source_rows':[{'label':'Total Revenue','unit':'INR'},{'label':'Diluted EPS','unit':'INR_PER_SHARE'}]}
    class Connection:
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def execute(self,*args,**kwargs):return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:[record]))
    monkeypatch.setattr(history,'engine',SimpleNamespace(connect=lambda:Connection()))
    saved=history.load_history('TCS',source='Reviewed reports',basis='CONSOLIDATED',currency='INR')
    rows={r['label']:r for r in saved['statements']['annual_income']['rows']}
    assert rows['Total Revenue']=={'label':'Total Revenue','values':[2670210000000],'unit':'INR'}
    assert rows['Diluted EPS']=={'label':'Diluted EPS','values':[136.01],'unit':'INR_PER_SHARE'}


@pytest.mark.skipif(os.getenv('JOVADO_FINANCIAL_INTEGRATION_TESTS') != '1', reason='Explicit local PostgreSQL integration run only')
def test_review_metadata_and_accounting_standard_survive_database_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv('JOVADO_FINANCIAL_DATA_DIR', str(tmp_path))
    symbol = 'ZZCOMPARISONTEST'
    payload = {'symbol': symbol, 'source': 'Reviewed integration reports', 'currency': 'INR',
               'retrieved_at': '2026-10-29T01:00:00+00:00', 'reported_on': '2026-10-15',
               'accounting_standard': 'IND_AS', 'source_url': 'https://example.org/reviewed.pdf',
               'statements': {'quarterly_income': statement(['2026-09-30'], Diluted_EPS=[1.2])}}
    payload['statements']['quarterly_income']['period_metadata'] = {'2026-09-30': {
        'period_kind': 'DISCRETE_QUARTER', 'eps_comparable': True,
        'review_note': 'Reviewed diluted EPS and split/bonus adjustment.'}}
    try:
        saved = history.save_capture(payload, basis='CONSOLIDATED')
        assert saved['accounting_standard'] == 'IND_AS'
        meta = saved['statements']['quarterly_income']['period_metadata']['2026-09-30']
        assert meta['eps_comparable'] is True
        assert meta['reported_on'] == '2026-10-15'
        assert meta['source_url'] == payload['source_url']
    finally:
        with history.engine.begin() as conn:
            conn.execute(text('DELETE FROM india.financial_statement_versions WHERE symbol=:s'), {'s': symbol})
            conn.execute(text('DELETE FROM india.financial_source_captures WHERE symbol=:s'), {'s': symbol})
def test_download_progress_distinguishes_active_waiting_and_unconfirmed_progress():
    from datetime import datetime, timedelta, timezone
    from app.engines.research.financial_history import _download_progress
    now = datetime(2026, 10, 29, 13, 30, tzinfo=timezone.utc)
    counts = {'QUEUED': 10, 'PARTIAL': 5, 'RETRY': 1}
    current = _download_progress(counts, active=True, latest_attempt=now, due=11, now=now)
    assert current['status'] == 'ACTIVE' and current['total'] == 16
    assert current['queued'] == 10
    assert _download_progress(counts, active=False, latest_attempt=now, due=11, now=now)['status'] == 'WAITING'
    assert _download_progress(counts, active=True, latest_attempt=now-timedelta(hours=1), due=11, now=now)['status'] == 'REVIEW'


def test_official_download_ledger_is_separate_from_statement_coverage(tmp_path, monkeypatch):
    import json
    from app.engines.research import financial_history
    monkeypatch.setattr(financial_history, 'archive_root', lambda: tmp_path)
    assert financial_history._official_download_status()['status'] == 'UNAVAILABLE'
    (tmp_path/'official-downloads.json').write_text(json.dumps({'documents': {
        'a': {'state':'DOWNLOADED','symbol':'TCS'}, 'b': {'state':'BLOCKED','symbol':'TCS'}}}))
    report = financial_history._official_download_status()
    assert report['states'] == {'DOWNLOADED': 1, 'BLOCKED': 1}
    assert report['symbols'] == ['TCS']
    assert 'not reviewed' in report['note']


def test_preferred_source_uses_one_consolidated_official_partition(monkeypatch):
    monkeypatch.setattr(history,'list_history_sources',lambda symbol:[
        {'source':'Yahoo Finance','basis':'UNDECLARED','currency':'INR','latest_period':'2026-09-30','periods':8},
        {'source':'NSE official structured · IND_AS','basis':'STANDALONE','currency':'INR','latest_period':'2026-09-30','periods':20},
        {'source':'NSE official structured · IND_AS','basis':'CONSOLIDATED','currency':'INR','latest_period':'2026-06-30','periods':16}])
    monkeypatch.setattr(history,'load_history',lambda symbol,**partition:partition)
    assert history.load_preferred_history('TCS')=={'source':'NSE official structured · IND_AS','basis':'CONSOLIDATED','currency':'INR'}


def test_structured_collection_reads_existing_ledger_without_creating_missing_stores(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setattr(history,'archive_root',lambda:tmp_path)
    db=sqlite3.connect(tmp_path/'official-structured.sqlite3')
    db.execute('CREATE TABLE documents(symbol TEXT,state TEXT)')
    db.executemany('INSERT INTO documents VALUES(?,?)',[('TCS','DOWNLOADED'),('TCS','QUEUED'),('INFY','IDENTITY_REVIEW')]);db.commit();db.close()
    report=history.structured_collection_status()
    assert report['stores']['NSE']['states']=={'DOWNLOADED':1,'QUEUED':1,'IDENTITY_REVIEW':1}
    assert report['stores']['NSE']['symbols']==1
    assert report['stores']['normalization']['status']=='UNAVAILABLE'
    assert not (tmp_path/'official-normalization.sqlite3').exists()


@pytest.mark.skipif(os.getenv('JOVADO_FINANCIAL_INTEGRATION_TESTS') != '1',reason='Explicit local PostgreSQL integration run only')
def test_official_partial_revision_does_not_relabel_previous_file_values(tmp_path,monkeypatch):
    monkeypatch.setenv('JOVADO_FINANCIAL_DATA_DIR',str(tmp_path))
    symbol='ZZOFFICIALTEST';source='NSE official structured · IND_AS'
    def report(day,metrics):
        from app.engines.research.official_financial_xbrl import VERSION
        return {'symbol':symbol,'source':source,'currency':'INR','retrieved_at':f'2026-10-{day}T01:00:00+00:00','reported_on':f'2026-10-{day}',
                'normalization_version':VERSION,
                'statements':{'annual_income':statement(['2026-03-31'],**metrics),
                              'annual_balance':statement(['2026-09-30'],Total_Assets=[100])}}
    try:
        history.save_capture(report('20',{'Total_Revenue':[100],'Net_Income':[10]}),basis='CONSOLIDATED')
        history.save_capture(report('21',{'Net_Income':[11]}),basis='CONSOLIDATED')
        saved=history.load_history(symbol,source=source,basis='CONSOLIDATED',currency='INR')
        assert saved['statements']['annual_income']['rows']==[{'label':'Net Income','values':[11]}]
        assert saved['statements']['annual_balance']['status']=='UNAVAILABLE'
        with history.engine.connect() as conn:
            assert conn.execute(text('SELECT count(*) FROM india.financial_statement_versions WHERE symbol=:s'),{'s':symbol}).scalar()==3
    finally:
        with history.engine.begin() as conn:
            conn.execute(text('DELETE FROM india.financial_statement_versions WHERE symbol=:s'),{'s':symbol})
            conn.execute(text('DELETE FROM india.financial_source_captures WHERE symbol=:s'),{'s':symbol})
