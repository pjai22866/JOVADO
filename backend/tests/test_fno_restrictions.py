from datetime import date, datetime, timezone
import io
import zipfile

import httpx
import pytest

from app.services.fno_restrictions import parse_ban, parse_mwpl, project, session_dates, symbol_restriction

NOW = datetime(2026, 10, 30, 5, tzinfo=timezone.utc)


def archive(day='29-OCT-2026', oi='900', limit='1000'):
    text = 'Date, ISIN, Scrip Name, NSE Symbol, MWPL, Open Interest, Future Equivalent Open Interest, Limit for Next Day\n'
    text += ''.join(f'{day},INE918Z01012,Sample,S{i},{limit},1500,{oi},100\n' for i in range(100))
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as zipped:
        zipped.writestr('combineoi_29102026.csv', text)
        zipped.writestr('combineoi_29102026.xml', '<unused/>')
    return stream.getvalue()


def test_effective_ban_date_is_not_publication_or_reference_date():
    assert parse_ban(b'Securities in Ban For Trade Date 30-OCT-2026:\n1,KAYNES\n2,SAIL\n', date(2026,10,30)) == ['KAYNES','SAIL']
    with pytest.raises(ValueError):
        parse_ban(b'Securities in Ban For Trade Date 29-OCT-2026:\n1,SAIL', date(2026,10,30))


@pytest.mark.parametrize('body', [b'', b'<html>blocked</html>', b'Securities in Ban For Trade Date 30-OCT-2026:', b'Securities in Ban For Trade Date 30-OCT-2026:\n1,SAIL\n2,SAIL', b'Securities in Ban For Trade Date 30-OCT-2026:\nNIL\n1,SAIL'])
def test_missing_or_malformed_ban_is_not_empty_clearance(body):
    with pytest.raises(ValueError):
        parse_ban(body,date(2026,10,30))


def test_explicit_empty_list_and_futeq_numerator():
    assert parse_ban(b'Securities in Ban For Trade Date 30-OCT-2026:\nNIL',date(2026,10,30)) == []
    assert parse_mwpl(archive(), date(2026,10,29))['S0']['utilization_pct'] == 90
    # Notional OI=1500 must never be used for the utilization numerator.
    with pytest.raises(ValueError):
        parse_mwpl(archive(),date(2026,10,28))


def test_nse_inline_nil_is_dated_and_cannot_have_members():
    body = b'Securities in Ban For Trade Date 30-OCT-2026: NIL'
    assert parse_ban(body, date(2026, 10, 30)) == []
    with pytest.raises(ValueError):
        parse_ban(body, date(2026, 10, 29))
    with pytest.raises(ValueError):
        parse_ban(body + b'\n1,SAIL', date(2026, 10, 30))


def test_official_dated_files_work_when_catalogue_is_unavailable(tmp_path, monkeypatch):
    from app.services import fno_restrictions as service

    expected = {
        service.CATALOG: httpx.Response(503),
        f'{service.ARCHIVE}/fo/sec_ban/fo_secban_30102026.csv':
            httpx.Response(200, content=b'Securities in Ban For Trade Date 30-OCT-2026: NIL'),
        f'{service.ARCHIVE}/nsccl/mwpl/combineoi_29102026.zip':
            httpx.Response(200, content=archive()),
        f'{service.ARCHIVE}/nsccl/mwpl/combineoi_28102026.zip':
            httpx.Response(200, content=archive(day='28-OCT-2026', oi='800')),
    }
    client = httpx.Client(transport=httpx.MockTransport(lambda request: expected[str(request.url)]))
    monkeypatch.setattr(service.httpx, 'Client', lambda **kwargs: client)
    saved = service.collect(NOW, root=tmp_path)
    assert service.project(saved, NOW)['status'] == 'READY'
    assert len(saved['records']) == 100 and saved['banned'] == []
    assert saved['records']['S0']['change_pp'] == 10
    assert set(saved['sources']) == {'ban', 'mwpl', 'prior_mwpl'}


@pytest.mark.parametrize('oi,limit', [('NaN','1000'),('-1','1000'),('100','0'),('inf','1000')])
def test_invalid_limits_or_futeq_fail_closed(oi,limit):
    with pytest.raises(ValueError):
        parse_mwpl(archive(oi=oi,limit=limit),date(2026,10,29))


def test_authoritative_membership_and_proximity_not_threshold_prediction():
    snapshot={'effective_date':'2026-10-30','reference_date':'2026-10-29','banned':['SAIL','KAYNES'], 'records':{
        'SAIL':{'utilization_pct':85},'KAYNES':{'utilization_pct':92.8},'OTHER':{'utilization_pct':96}},'sources':{},'warnings':[]}
    result=project(snapshot,NOW)
    assert result['status']=='READY'
    rows={row['symbol']:row for row in result['rows']}
    assert rows['SAIL']['watch']=='NEAR_EXIT'
    assert rows['KAYNES']['ban_status']=='IN_BAN'  # below 95 does not exit ban
    assert rows['OTHER']['ban_status']=='NOT_IN_BAN'  # >95 does not override the official list
    assert rows['OTHER']['watch']=='NEAR_ENTRY'
    assert symbol_restriction(result,'MISSING')['ban_status']=='UNKNOWN'
    assert project(snapshot,datetime(2026,11,2,5,tzinfo=timezone.utc))['rows']==[]
    assert project(snapshot,NOW,'Refresh failed')['status']=='PARTIAL'


def test_mwpl_staleness_does_not_erase_current_official_ban():
    result=project({'effective_date':'2026-10-30','reference_date':'2026-10-28','banned':['SAIL'],'records':{'SAIL':{'utilization_pct':79}}},NOW)
    assert result['status']=='PARTIAL'
    assert result['rows'][0]['ban_status']=='IN_BAN'
    assert result['rows'][0]['watch']=='IN_BAN'
    assert result['rows'][0]['distance_to_threshold_pp'] is None


def test_holiday_and_weekend_use_verified_sessions():
    assert session_dates(datetime(2026,11,1,5,tzinfo=timezone.utc))[:2] == (date(2026,11,2),date(2026,10,30))
    assert session_dates(datetime(2026,10,20,5,tzinfo=timezone.utc))[:2] == (date(2026,10,21),date(2026,10,19))


def test_persisted_source_integrity_failure_withholds_clearance(tmp_path, monkeypatch):
    import hashlib
    import json
    from app.services import fno_restrictions as service
    monkeypatch.setenv('JOVADO_FNO_RESTRICTIONS_DIR',str(tmp_path))
    raw=b'Securities in Ban For Trade Date 30-OCT-2026:\nNIL'
    (tmp_path/'originals').mkdir()
    (tmp_path/'originals'/'ban.raw').write_bytes(raw)
    saved={'effective_date':'2026-10-30','banned':[], 'sources':{'ban':{'archive_file':'ban.raw','sha256':hashlib.sha256(raw).hexdigest()}}}
    (tmp_path/'2026-10-30.json').write_text(json.dumps(saved))
    assert service.restrictions_snapshot(NOW,refresh=False)['ban_available']
    (tmp_path/'originals'/'ban.raw').write_bytes(b'corrupt')
    result=service.restrictions_snapshot(NOW,refresh=False)
    assert result['status']=='UNKNOWN' and not result['ban_available'] and result['rows']==[]


def test_download_rejects_untrusted_redirect_targets():
    from app.services.fno_restrictions import _download
    for url in ['http://nsearchives.nseindia.com/file.csv','https://example.com/file.csv','https://nsearchives.nseindia.com@evil.test/file.csv']:
        with pytest.raises(ValueError):
            _download(None,url)
