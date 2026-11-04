import csv
import json
import sqlite3

from app.engines.data.jobs import audit_official_financial_coverage as job
from app.engines.research import financial_history
from app.engines.research.official_financial_xbrl import VERSION


def test_audit_excludes_confirmed_etfs_and_keeps_raw_and_statement_gaps_separate(tmp_path,monkeypatch):
    for name in ['official-structured.sqlite3','official-bse.sqlite3']:
        with sqlite3.connect(tmp_path/name) as db:
            db.execute('CREATE TABLE documents(key TEXT,symbol TEXT,state TEXT,reason TEXT,url TEXT)')
            if name.startswith('official-structured'):
                db.execute("INSERT INTO documents VALUES('x','TEST','IDENTITY_REVIEW','Identity changed','https://nsearchives.nseindia.com/x.xml')")
            else:db.execute("INSERT INTO documents VALUES('b','TEST','DOWNLOADED',NULL,'https://www.bseindia.com/XBRLFILES/x.html')")
    with sqlite3.connect(tmp_path/'official-normalization.sqlite3') as db:
        db.execute('CREATE TABLE documents(document_key TEXT,symbol TEXT,version TEXT,state TEXT,reason TEXT)')
        db.execute("INSERT INTO documents VALUES('x','TEST',?,'REVIEW','Missing source dates')",(VERSION,))
    inventory=tmp_path/'inventory.json';inventory.write_text(json.dumps([{'symbol':'TEST','name':'=unsafe formula'},{'symbol':'ETFTEST','name':'ETF'}]))
    etfs=tmp_path/'etfs.csv';etfs.write_text('Symbol\nETFTEST\n')
    called=[]
    def load(symbol):
        called.append(symbol)
        return {'source':'NSE official structured · IND_AS','basis':'CONSOLIDATED','currency':'INR',
                'history_coverage':{'status':'PARTIAL','streams':{'annual_income':{'status':'PARTIAL','observed_periods':1,'missing_periods':['2025-03-31'],'incomplete_metrics':[{'period':'2026-03-31','metrics':['Net Income']}]}}}}
    monkeypatch.setattr(job,'load_preferred_history',load)
    report=job.run(tmp_path,inventory,etfs)
    assert called==['TEST']
    assert report['states']=={'OFFICIAL_HISTORY_PARTIAL':1,'COMPANY_STATEMENTS_NOT_APPLICABLE_OFFICIAL_ETF':1}
    assert report['review_states']=={'IDENTITY_REVIEW':1,'STATEMENT_MAPPING_NOT_RUN':1,'REVIEW':1}
    rows=list(csv.DictReader((tmp_path/'official-financial-coverage.csv').read_text(encoding='utf-8-sig').splitlines()))
    assert rows[0]['name']=="'=unsafe formula"
    assert rows[0]['missing_targets']=='annual_income:2025-03-31'
    assert 'Net Income' in rows[0]['incomplete_metrics']
    with sqlite3.connect(tmp_path/'official-structured.sqlite3') as db:
        assert db.execute('SELECT state FROM documents').fetchone()[0]=='IDENTITY_REVIEW'
    monkeypatch.setattr(financial_history,'archive_root',lambda:tmp_path)
    assert financial_history.official_coverage_status()['states']==report['states']


def test_inventory_download_is_bounded_and_reports_missing_audit(tmp_path,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.research.stock_profile import router
    monkeypatch.setattr(financial_history,'archive_root',lambda:tmp_path)
    app=FastAPI();app.include_router(router)
    with TestClient(app) as client:
        prefix='/api/research/stock-profile/financial-history/official-inventory/'
        assert client.get(prefix+'coverage').status_code==404
        assert client.get(prefix+'other').status_code==422
        (tmp_path/'official-financial-coverage.csv').write_text('symbol\nTEST\n')
        result=client.get(prefix+'coverage')
        assert result.status_code==200 and result.text=='symbol\nTEST\n'
        assert 'attachment;' in result.headers['content-disposition']


def test_resolved_raw_schema_hold_is_not_exported_as_an_unresolved_mapping_gap(tmp_path):
    for name in ['official-structured.sqlite3','official-bse.sqlite3']:
        with sqlite3.connect(tmp_path/name) as db:
            db.execute('CREATE TABLE documents(key TEXT,symbol TEXT,state TEXT,reason TEXT,url TEXT)')
            if name.startswith('official-structured'):
                db.execute("INSERT INTO documents VALUES('fixed','TEST','DATA_REVIEW','Raw contexts missing','https://nsearchives.nseindia.com/fixed.xml')")
                db.execute("INSERT INTO documents VALUES('held','TEST','DATA_REVIEW','Raw contexts missing','https://nsearchives.nseindia.com/held.xml')")
    with sqlite3.connect(tmp_path/'official-normalization.sqlite3') as db:
        db.execute('CREATE TABLE documents(document_key TEXT,symbol TEXT,version TEXT,state TEXT,reason TEXT)')
        db.execute("INSERT INTO documents VALUES('fixed','TEST',?,'IMPORTED','Partial supported import: YTD withheld')",(VERSION,))
    rows=list(job.review_rows(tmp_path))
    assert not any(r['document_key']=='fixed' and r['stage']=='NSE original' for r in rows)
    assert any(r['document_key']=='fixed' and r['reason']=='Partial supported import: YTD withheld' for r in rows)
    assert any(r['document_key']=='held' and r['stage']=='NSE original' for r in rows)
