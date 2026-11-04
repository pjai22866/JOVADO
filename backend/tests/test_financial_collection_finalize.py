import gzip
import json
import sqlite3
import zipfile

from app.engines.data.jobs import collect_official_financial_history as collection
from app.engines.data.jobs import finalize_financial_collection as job


def test_audit_does_not_confuse_empty_download_queue_with_calculation_readiness(tmp_path):
    db=collection.connect(tmp_path)
    raw=b'original official evidence';sha=collection.digest(raw)
    p=tmp_path/'TCS/structured/original.xml.gz';p.parent.mkdir(parents=True);p.write_bytes(gzip.compress(raw))
    fp=p.with_name('facts.json.gz');fp.write_bytes(gzip.compress(json.dumps({'review_status':'NOT_REVIEWED','normalised_statement_import':False}).encode()))
    db.execute('INSERT INTO documents(key,state,sha256,artifact_path,facts_path) VALUES(?,?,?,?,?)',('one','DOWNLOADED',sha,str(p.relative_to(tmp_path)),str(fp.relative_to(tmp_path))))
    db.commit()
    report=job.audit(tmp_path)
    assert report['checks_passed'] and report['checked_original_files']==1
    assert report['financial_calculation_readiness']=='NOT_CERTIFIED_BY_RAW_DOWNLOAD'
    p.write_bytes(gzip.compress(b'changed'))
    assert not job.audit(tmp_path)['checks_passed']


def test_local_backup_retains_originals_and_uses_consistent_sqlite_snapshot(tmp_path):
    db=collection.connect(tmp_path)
    p=tmp_path/'TCS/structured/sample.xml.gz';p.parent.mkdir(parents=True);p.write_bytes(gzip.compress(b'original'))
    normalized=sqlite3.connect(tmp_path/'official-normalization.sqlite3')
    normalized.execute('CREATE TABLE documents(document_key TEXT,state TEXT)')
    normalized.execute("INSERT INTO documents VALUES('test','IMPORTED')");normalized.commit();normalized.close()
    report=job.backup(tmp_path)
    assert report['zip_crc_verified']
    with zipfile.ZipFile(report['path']) as z:
        assert 'official-structured.sqlite3' in z.namelist()
        assert 'official-normalization.sqlite3' in z.namelist()
        assert z.read('TCS/structured/sample.xml.gz')==p.read_bytes()
        assert not any(name.startswith('backups/') for name in z.namelist())
