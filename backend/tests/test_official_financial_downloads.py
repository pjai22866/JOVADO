import json
from pathlib import Path

import pytest
import requests

from app.engines.data.jobs import download_official_financials as job


def test_discovery_reads_real_download_links_and_ignores_third_parties():
    html = b'''<a onclick="return fnDownloadpdf('https://investors.larsentoubro.com/upload/Quarterly/FY2026-results.pdf')">Results</a>
    <a href="https://example.org/fake.pdf">Advert</a><a href="javascript:bad()">Ignore</a>'''
    links = job.document_links(html, job.REGISTRY['LT']['pages'][0], 'LT')
    assert len(links) == 1
    assert next(iter(links)).endswith('FY2026-results.pdf')
    assert not job.allowed('LT', 'https://investors.larsentoubro.com.evil.example/a.pdf')
    assert not job.allowed('LT', 'https://user:pass@investors.larsentoubro.com/a.pdf')


def test_bank_page_does_not_collect_unrelated_legal_and_product_pdfs():
    html = b'<a href="/content/deposit-policy.pdf">Policy</a><a href="/financial-results/2025-2026/result.pdf">Result</a>'
    assert len(job.document_links(html, job.REGISTRY['HDFCBANK']['pages'][0], 'HDFCBANK')) == 1
    assert job.relevant('/2025-2026/results.pdf', 2021)
    assert not job.relevant('/2003-2004/results.pdf', 2021)


class Response:
    is_redirect = False
    headers = {}
    def __init__(self, content=b'%PDF-1.7\noriginal', status=200):
        self.content, self.status_code = content, status
    def raise_for_status(self):
        if self.status_code != 200:
            raise requests.HTTPError(response=self)
    def iter_content(self, size):
        yield self.content
    def close(self):
        pass


def test_download_resume_checks_file_signature_and_preserves_review_pending(tmp_path, monkeypatch):
    ledger = job.Ledger(tmp_path)
    url = 'https://investors.larsentoubro.com/upload/Quarterly/FY2026-result.pdf'
    ledger.add('LT', url, job.REGISTRY['LT']['pages'][0])
    calls = []
    monkeypatch.setattr(job, 'fetch', lambda *a, **k: calls.append(a) or Response())
    monkeypatch.setattr(job, 'archive_document', lambda *a: 'saved')
    assert job.download(ledger, ['LT'], 10, delay=0) == 1
    item = next(iter(ledger.data['documents'].values()))
    assert item['state'] == 'DOWNLOADED' and item['review_status'] == 'NOT_REVIEWED'
    assert (tmp_path / item['artifact_path']).read_bytes().startswith(b'%PDF-')
    restored = job.Ledger(tmp_path)
    assert job.download(restored, ['LT'], 10, delay=0) == 0
    assert len(calls) == 1
    (tmp_path / item['artifact_path']).unlink()
    assert job.download(restored, ['LT'], 10, delay=0) == 1
    assert len(calls) == 2


def test_access_block_is_recorded_and_never_automatically_retried(tmp_path, monkeypatch):
    ledger = job.Ledger(tmp_path)
    ledger.add('TCS', job.REGISTRY['TCS']['seeds'][1], job.REGISTRY['TCS']['pages'][0])
    def blocked(*a, **k):
        Response(status=403).raise_for_status()
    monkeypatch.setattr(job, 'fetch', blocked)
    job.download(ledger, ['TCS'], 10, delay=0)
    assert next(iter(ledger.data['documents'].values()))['state'] == 'BLOCKED'
    assert job.download(ledger, ['TCS'], 10, delay=0) == 0


def test_html_error_page_never_becomes_a_saved_report(tmp_path, monkeypatch):
    ledger = job.Ledger(tmp_path)
    ledger.add('LT', 'https://investors.larsentoubro.com/fail.pdf', job.REGISTRY['LT']['pages'][0])
    monkeypatch.setattr(job, 'fetch', lambda *a, **k: Response(b'<html>access error</html>'))
    job.download(ledger, ['LT'], 10, delay=0)
    assert next(iter(ledger.data['documents'].values()))['state'] == 'RETRY_REVIEW'
    assert not list(tmp_path.rglob('*.pdf'))


def test_redirect_is_checked_before_following_and_download_size_is_bounded():
    class Session:
        def get(self, *args, **kwargs):
            r = Response();r.is_redirect = True;r.headers = {'Location': 'https://example.org/private.pdf'}
            return r
    with pytest.raises(ValueError, match='outside'):
        job.fetch(Session(), 'LT', job.REGISTRY['LT']['pages'][0])
    with pytest.raises(ValueError, match='size limit'):
        job.body(Response(b'x' * 20), 10)
