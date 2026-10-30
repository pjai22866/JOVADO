import gzip
import json
from datetime import date

import pytest
import requests

from app.engines.data.jobs import collect_official_financial_history as job

URL='https://nsearchives.nseindia.com/corporate/xbrl/test.xml'
RAW=b'''<?xml version="1.0"?><xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:f="urn:financial">
<xbrli:context id="q"><xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:unit id="INR"><xbrli:measure>INR</xbrli:measure></xbrli:unit>
<f:Symbol contextRef="q">TCS</f:Symbol><f:Revenue contextRef="q" unitRef="INR" decimals="-7">0</f:Revenue></xbrli:xbrl>'''


def row(**kw):
    return dict(symbol='TCS',company='Tata Consultancy Services',period='2026-09-30',basis='CONSOLIDATED',frequency='INTEGRATED',published='2026-10-08T12:00:00',url=URL,route='test',original={},**kw)


def test_selection_prefers_single_basis_and_latest_revision_and_deduplicates():
    old=row();new={**old,'published':'2026-10-09T12:00:00','url':URL.replace('test','revised')}
    standalone={**new,'basis':'STANDALONE','url':URL.replace('test','standalone')}
    annual={**new,'frequency':'ANNUAL'}
    inv=[{'symbol':'TCS','action_group':'HISTORY_BACKFILL'},{'symbol':'NV20','action_group':'IDENTITY_REVIEW'}]
    files,coverage=job.plan([old,new,standalone,annual],inv,date(2026,10,30))
    assert len(files)==1 and files[0]['url']==new['url'] and files[0]['frequency']=='ANNUAL'
    assert coverage[0]['preferred_basis']=='CONSOLIDATED'
    assert len(coverage[0]['target_quarters'])==20 and coverage[1]['instrument_review']


def test_new_revision_without_structured_link_does_not_silently_use_superseded_file():
    old=row();new={**old,'published':'2026-10-09T12:00:00','url':''}
    files,coverage=job.plan([old,new],[{'symbol':'TCS','action_group':'HISTORY_BACKFILL'}],date(2026,10,30))
    assert not files and coverage[0]['filings_without_xml']==1


def test_raw_xbrl_keeps_units_periods_and_zero_without_approving_numbers():
    parsed=job.parse_xbrl(RAW,'TCS')
    assert parsed['facts'][1]['text']=='0'
    assert parsed['facts'][1]['attributes']['decimals']=='-7'
    assert '2026-07-01' in parsed['contexts']['q']
    assert parsed['review_status']=='NOT_REVIEWED' and not parsed['normalised_statement_import']
    with pytest.raises(ValueError,match='symbol'):
        job.parse_xbrl(RAW,'INFY')
    with pytest.raises(ValueError,match='declarations'):
        job.parse_xbrl(b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>'+RAW,'TCS')
    with pytest.raises(ValueError,match='Expected an XBRL'):
        job.parse_xbrl(b'<html>access denied</html>','TCS')


def setup(tmp):
    db=job.connect(tmp);r=row();job.enqueue(db,[r])
    key=job.digest(f"TCS:{URL}".encode())
    job.write_json(tmp/'required-structured-manifest.json',{'keys':[key]})
    return db


def test_download_preserves_original_bytes_and_resumes_without_network(tmp_path,monkeypatch):
    db=setup(tmp_path);calls=[]
    monkeypatch.setattr(job,'fetch',lambda *a,**k:(calls.append(1) or RAW,URL))
    assert job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)==1
    state,sha,p,f=db.execute('SELECT state,sha256,artifact_path,facts_path FROM documents').fetchone()
    assert state=='DOWNLOADED' and gzip.decompress((tmp_path/p).read_bytes())==RAW
    assert job.digest(RAW)==sha and (tmp_path/f).is_file()
    assert job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)==0 and len(calls)==1
    (tmp_path/p).unlink()
    assert job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)==1


def test_access_block_stops_batch_and_is_not_retried(tmp_path,monkeypatch):
    db=setup(tmp_path)
    def blocked(*args,**kwargs):
        r=requests.Response();r.status_code=403
        raise requests.HTTPError(response=r)
    monkeypatch.setattr(job,'fetch',blocked)
    assert job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)==1
    assert db.execute('SELECT state FROM documents').fetchone()[0]=='BLOCKED'
    assert job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)==0


def test_old_symbol_is_preserved_for_review_without_stopping_other_issuers(tmp_path,monkeypatch):
    db=setup(tmp_path)
    monkeypatch.setattr(job,'fetch',lambda *a,**k:(RAW.replace(b'>TCS<',b'>OLDNAME<'),URL))
    job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)
    state,p,reason=db.execute('SELECT state,artifact_path,reason FROM documents').fetchone()
    assert state=='IDENTITY_REVIEW' and (tmp_path/p).is_file() and 'OLDNAME' in reason
    assert job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)==0


def test_only_official_financial_xml_paths_allowed():
    assert job.allowed(URL)
    for u in ('http://nsearchives.nseindia.com/corporate/xbrl/test.xml',
              URL.replace('nseindia.com','nseindia.com.evil.example'),
              URL.replace('test.xml','test.pdf'),
              URL.replace('/corporate/xbrl/','/other/')):
        assert not job.allowed(u)


def test_unrecognised_context_schema_preserves_evidence_without_network_circuit(tmp_path,monkeypatch):
    db=setup(tmp_path)
    raw=RAW.replace(b'xbrli:context',b'f:context')
    monkeypatch.setattr(job,'fetch',lambda *a,**k:(raw,URL))
    job.collect(db,tmp_path,None,limit=5,delay=0,max_seconds=20)
    state,p=db.execute('SELECT state,artifact_path FROM documents').fetchone()
    assert state=='DATA_REVIEW' and gzip.decompress((tmp_path/p).read_bytes())==raw


def test_reused_url_with_newer_publication_retains_old_revision_and_collects_new_bytes(tmp_path):
    db=setup(tmp_path)
    db.execute("UPDATE documents SET state='DOWNLOADED',sha256='oldsha',artifact_path='old.xml.gz'");db.commit()
    newer={**row(),'published':'2026-10-10T12:00:00'}
    job.enqueue(db,[newer])
    records=db.execute('SELECT published,state,sha256,artifact_path FROM documents ORDER BY published').fetchall()
    assert len(records)==2 and records[0][1:] == ('DOWNLOADED','oldsha','old.xml.gz')
    assert records[1][1:] == ('QUEUED',None,None)
    job.enqueue(db,[row()])
    assert db.execute("SELECT count(*) FROM documents WHERE published='2026-10-10T12:00:00'").fetchone()[0]==1
