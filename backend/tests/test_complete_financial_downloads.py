from datetime import date

from app.engines.data.jobs.complete_financial_downloads import recovery_plan,renamed_instruments


def filing(symbol='ABC', basis='STANDALONE', name='sample', published='2025-08-01'):
    return dict(symbol=symbol, period='2025-06-30', basis=basis,
                url=f'https://nsearchives.nseindia.com/corporate/xbrl/{name}.xml',
                published=published, frequency='QUARTERLY')


def coverage(symbol='ABC'):
    return [dict(symbol=symbol, instrument_review=False, preferred_basis='CONSOLIDATED',
                 target_quarters=['2025-06-30'], annual_index_periods=[])]


def test_archived_review_original_is_not_downloaded_again():
    row=filing()
    selected,missing=recovery_plan([row],coverage(),[{**row,'artifact_path':'saved.gz','state':'IDENTITY_REVIEW'}])
    assert not selected and not missing


def test_missing_period_can_archive_standalone_without_approving_combined_calculations():
    selected,missing=recovery_plan([filing()],coverage(),[])
    assert not missing
    assert selected[0]['basis']=='STANDALONE'
    assert selected[0]['preferred_basis']=='CONSOLIDATED'
    assert selected[0]['calculation_alias_approved'] is False


def test_broken_preferred_reference_uses_explicit_alternative_and_excludes_etfs():
    broken=filing(basis='CONSOLIDATED',name='broken')
    selected,_=recovery_plan([broken,filing()],coverage(),[{**broken,'state':'SOURCE_UNAVAILABLE'}])
    assert [r['url'] for r in selected]==[filing()['url']]
    assert recovery_plan([filing()],coverage(),[],excluded=['ABC'])==([],[])


def test_verified_rename_is_download_provenance_only():
    old=coverage('OLD');old[0]['instrument_review']=True
    selected,missing=recovery_plan([filing('NEW')],old,[],renames={'OLD':('NEW',[{'old':'OLD','new':'NEW','effective':'2025-01-01'}])})
    assert not missing and selected[0]['symbol']=='NEW'
    assert selected[0]['requested_symbol']=='OLD'
    assert selected[0]['rename_evidence']
    assert selected[0]['calculation_alias_approved'] is False


def test_rename_audit_rejects_ambiguous_future_and_cyclic_links(tmp_path):
    folder=tmp_path/'verification-2026-10-30';folder.mkdir()
    (folder/'official-symbol-changes.csv').write_text(
        'OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\nOLD,NEW,01-OCT-2026\n'
        'AMBIG,NEW,01-OCT-2026\nAMBIG,OTHER,02-OCT-2026\n'
        'FUTURE,NEW,01-NOV-2026\nA,B,01-OCT-2026\nB,A,01-OCT-2026\n')
    mapped=renamed_instruments(tmp_path,date(2026,10,31),{'NEW','OTHER','A','B'})
    assert set(mapped)=={'OLD'}
