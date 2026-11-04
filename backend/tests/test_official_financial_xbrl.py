from datetime import datetime, timezone

import pytest

from app.engines.research.official_financial_xbrl import normalize_instance, FilingReview

NOW=datetime(2026,10,30,tzinfo=timezone.utc)
META={'symbol':'TEST','basis':'CONSOLIDATED','period':'2026-09-30','url':'https://nsearchives.nseindia.com/corporate/xbrl/INTEGRATED_FILING_INDAS_TEST.xml','original':{}}


def document():
    ns='http://www.sebi.gov.in/xbrl/2026-01-31/in-capmkt'
    header={'Symbol':'TEST','ISIN':'INE144J01027','NatureOfReportStandaloneConsolidated':'Consolidated','DescriptionOfPresentationCurrency':'INR','DateOfBoardMeetingWhenFinancialResultsWereApproved':'2026-10-20','DateOfStartOfFinancialYear':'2026-04-01','DateOfEndOfFinancialYear':'2027-03-31','LevelOfRounding':'Crores'}
    contexts=''
    for key,start,end in [('q','2026-07-01','2026-09-30'),('ytd','2026-04-01','2026-09-30'),('year','2025-04-01','2026-03-31')]:
        contexts+=f'<x:context id="{key}"><x:entity><x:identifier scheme="test">1</x:identifier></x:entity><x:period><x:startDate>{start}</x:startDate><x:endDate>{end}</x:endDate></x:period></x:context>'
    contexts+='<x:context id="instant"><x:entity><x:identifier scheme="test">1</x:identifier></x:entity><x:period><x:instant>2026-03-31</x:instant></x:period></x:context>'
    facts=''.join(f'<f:{tag} contextRef="q">{value}</f:{tag}>' for tag,value in header.items())
    for cid in ['q','ytd','year']:
        for tag,value in [('RevenueFromOperations','1000000000'),('ProfitLossForPeriod','100000000'),('ProfitOrLossAttributableToOwnersOfParent','90000000'),('ProfitOrLossAttributableToNonControllingInterests','10000000'),('CashFlowsFromUsedInOperatingActivities','-12000000')]:
            facts+=f'<f:{tag} contextRef="{cid}" unitRef="rupees" decimals="-3">{value}</f:{tag}>'
        facts+=f'<f:DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations contextRef="{cid}" unitRef="eps" decimals="INF">3.5</f:DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations>'
    for tag,value in [('Assets','500000000'),('Liabilities','200000000'),('Equity','300000000'),('EquityAttributableToOwnersOfParent','280000000')]:
        facts+=f'<f:{tag} contextRef="instant" unitRef="rupees" decimals="-3">{value}</f:{tag}>'
    return f'''<x:xbrl xmlns:x="http://www.xbrl.org/2003/instance" xmlns:f="{ns}" xmlns:iso="http://www.xbrl.org/2003/iso4217" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
    {contexts}<x:unit id="rupees"><x:measure>iso:INR</x:measure></x:unit><x:unit id="eps"><x:divide><x:unitNumerator><x:measure>iso:INR</x:measure></x:unitNumerator><x:unitDenominator><x:measure>x:shares</x:measure></x:unitDenominator></x:divide></x:unit>{facts}</x:xbrl>'''.encode()


def mapped(raw=None,metadata=None):
    return normalize_instance(raw or document(),metadata or META,expected_isin='INE144J01027',checksum='abc',now=NOW)


def metric(result,section,label):
    return next(row['values'][0] for row in result['statements'][section]['rows'] if row['label']==label)


def test_xbrl_decimals_and_display_rounding_are_not_multipliers():
    result=mapped()
    assert metric(result,'quarterly_income','Total Revenue')==1_000_000_000
    assert metric(result,'quarterly_income','Diluted EPS')==3.5
    assert metric(result,'quarterly_income','Net Income')==90_000_000
    assert metric(result,'quarterly_income','Group Profit After Tax')==100_000_000
    assert result['statements']['quarterly_income']['period_metadata']['2026-09-30']['eps_comparable'] is False


def test_ytd_cash_is_separate_from_discrete_quarter_and_annual():
    result=mapped()
    for key,kind in [('quarterly_cash','DISCRETE_QUARTER'),('cumulative_cash','CUMULATIVE_YTD'),('annual_cash','ANNUAL')]:
        assert metric(result,key,'Operating Cash Flow')==-12_000_000
        assert next(iter(result['statements'][key]['period_metadata'].values()))['period_kind']==kind
    assert result['statements']['annual_balance']['periods']==['2026-03-31']


@pytest.mark.parametrize('before,after',[(b'>TEST<',b'>OTHER<'),(b'>INE144J01027<',b'>INE144J01019<'),(b'>Consolidated<',b'>Standalone<'),(b'>INR<',b'>USD<'),(b'>1000000000<',b'>NaN<')])
def test_identity_basis_currency_or_reconciliation_errors_are_not_imported(before,after):
    with pytest.raises(FilingReview):mapped(document().replace(before,after))


def test_nil_is_missing_and_zero_is_retained():
    raw=document().replace(b'<f:RevenueFromOperations contextRef="q" unitRef="rupees" decimals="-3">1000000000</f:RevenueFromOperations>',b'<f:RevenueFromOperations contextRef="q" unitRef="rupees" decimals="-3" xsi:nil="true"/>')
    result=mapped(raw)
    assert not any(row['label']=='Total Revenue' for row in result['statements']['quarterly_income']['rows'])
    assert metric(mapped(document().replace(b'>1000000000<',b'>0<')),'quarterly_income','Total Revenue')==0


def test_duplicate_values_or_inline_scaling_require_review():
    raw=document().replace(b'</x:xbrl>',b'<f:RevenueFromOperations contextRef="q" unitRef="rupees" decimals="-3">2</f:RevenueFromOperations></x:xbrl>')
    with pytest.raises(FilingReview,match='duplicate'):mapped(raw)
    with pytest.raises(FilingReview,match='scaling'):mapped(document().replace(b'unitRef="rupees"',b'unitRef="rupees" scale="7"',1))


def test_dimension_slices_never_replace_company_totals():
    raw=document().replace(b'<x:context id="q">',b'<x:context id="q"><x:scenario/>')
    result=mapped(raw)
    assert 'quarterly_income' not in result['statements']


def test_legacy_missing_context_uses_only_explicit_dates_basis_and_index_isin():
    import re
    raw=document().decode().replace('http://www.sebi.gov.in/xbrl/2026-01-31/in-capmkt','http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin')
    raw=re.sub(r'<f:ISIN .*?</f:ISIN>', '', raw)
    raw=re.sub(r'<f:DateOfBoardMeetingWhenFinancialResultsWereApproved .*?</f:DateOfBoardMeetingWhenFinancialResultsWereApproved>', '', raw)
    raw=re.sub(r'<x:context id="q">.*?</x:context>', '', raw).replace('contextRef="q"','contextRef="OneD"')
    raw=raw.replace('</x:xbrl>','<f:DateOfStartOfReportingPeriod contextRef="OneD">2026-07-01</f:DateOfStartOfReportingPeriod><f:DateOfEndOfReportingPeriod contextRef="OneD">2026-09-30</f:DateOfEndOfReportingPeriod></x:xbrl>')
    meta={**META,'published':'2026-10-21T10:00:00','original':{'isin':'INE144J01027'}}
    result=mapped(raw.encode(),meta)
    detail=result['statements']['quarterly_income']['period_metadata']['2026-09-30']
    assert detail['context_recovered_from_explicit_legacy_dates'] is True
    assert detail['identity_reference']=='ARCHIVED_EXCHANGE_INDEX_ISIN'
    assert detail['disclosure_date_source']=='EXCHANGE_PUBLICATION_NOT_BOARD_APPROVAL'
    assert result['reported_on']=='2026-10-21'
    with pytest.raises(FilingReview,match='ISIN'):
        mapped(raw.encode(),{**meta,'original':{'isin':'INE144J01019'}})
    without=raw.replace('<f:DateOfStartOfReportingPeriod contextRef="OneD">2026-07-01</f:DateOfStartOfReportingPeriod>','')
    assert 'quarterly_income' not in mapped(without.encode(),meta)['statements']


def test_current_taxonomy_cannot_fall_back_to_index_identity():
    import re
    raw=re.sub(rb'<f:ISIN .*?</f:ISIN>',b'',document())
    with pytest.raises(FilingReview,match='ISIN'):
        mapped(raw,{**META,'original':{'isin':'INE144J01027'}})


def test_legacy_contradictory_ytd_context_cannot_erase_independent_valid_quarter():
    import re
    raw=document().decode().replace('http://www.sebi.gov.in/xbrl/2026-01-31/in-capmkt',
                                  'http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin')
    raw=raw.replace('id="q"','id="OneD"').replace('contextRef="q"','contextRef="OneD"')
    raw=raw.replace('id="ytd"','id="FourD"').replace('contextRef="ytd"','contextRef="FourD"')
    # The archived legacy writer incorrectly repeats quarter dates for FourD,
    # while explicitly reporting that FourD is six months. Do not guess which
    # dates are right, and do not let this context suppress the valid quarter.
    raw=raw.replace('<x:startDate>2026-04-01</x:startDate>','<x:startDate>2026-07-01</x:startDate>')
    raw=raw.replace('<f:RevenueFromOperations contextRef="FourD" unitRef="rupees" decimals="-3">1000000000',
                    '<f:RevenueFromOperations contextRef="FourD" unitRef="rupees" decimals="-3">2500000000')
    fields=''
    for cid,start in [('OneD','2026-07-01'),('FourD','2026-04-01')]:
        fields+=f'<f:DateOfStartOfReportingPeriod contextRef="{cid}">{start}</f:DateOfStartOfReportingPeriod><f:DateOfEndOfReportingPeriod contextRef="{cid}">2026-09-30</f:DateOfEndOfReportingPeriod>'
    result=mapped(raw.replace('</x:xbrl>',fields+'</x:xbrl>').encode())
    assert metric(result,'quarterly_income','Total Revenue')==1_000_000_000
    assert 'cumulative_income' not in result['statements']
    assert any(x['contexts']==['FourD'] for x in result['withheld_contexts'])
    assert result['statements']['quarterly_income']['period_metadata']['2026-09-30']['eps_comparable'] is False


@pytest.mark.parametrize('matching_identity,expected_state',[(True,'MAPPED'),(False,'REVIEW')])
def test_collector_schema_hold_is_revalidated_without_releasing_identity(tmp_path,matching_identity,expected_state):
    import csv,json
    from app.engines.data.jobs import collect_official_financial_history as collection
    from app.engines.data.jobs.import_official_financial_xbrl import run
    row={**META,'published':'2026-10-20T00:00:00'}
    db=collection.connect(tmp_path);collection.enqueue(db,[row])
    sha,path=collection.archive_raw(tmp_path,'TEST',document())
    db.execute("UPDATE documents SET state='DATA_REVIEW',sha256=?,artifact_path=?",(sha,str(path)));db.commit();db.close()
    key=collection.digest(f"TEST:{META['url']}".encode())
    (tmp_path/'required-structured-manifest.json').write_text(json.dumps({'keys':[key]}))
    master=tmp_path/'master.csv'
    with master.open('w',newline='') as f:
        writer=csv.writer(f);writer.writerow(['SYMBOL',' ISIN NUMBER'])
        writer.writerow(['TEST','INE144J01027' if matching_identity else 'INE144J01019'])
        writer.writerows((f'UNUSED{i}','INE144J01027') for i in range(999))
    result=run(tmp_path,master)
    assert result['states']=={expected_state:1}


def test_interim_header_cannot_turn_half_year_balance_into_annual():
    raw=document().replace(b'>2027-03-31<',b'>2026-09-30<').replace(b'<x:instant>2026-03-31</x:instant>',b'<x:instant>2026-09-30</x:instant>')
    result=mapped(raw)
    assert result['statements']['quarterly_balance']['periods']==['2026-09-30']
    assert 'annual_balance' not in result['statements']


def test_duplicate_unmapped_cash_disclosure_is_never_a_calculation_input():
    extra=b'<f:CashAndCashEquivalentsCashFlowStatement contextRef="q" unitRef="rupees" decimals="-3">12</f:CashAndCashEquivalentsCashFlowStatement><f:CashAndCashEquivalentsCashFlowStatement contextRef="q" unitRef="rupees" decimals="-3">99</f:CashAndCashEquivalentsCashFlowStatement>'
    result=mapped(document().replace(b'</x:xbrl>',extra+b'</x:xbrl>'))
    assert metric(result,'quarterly_income','Net Income')==90_000_000
    assert not any(row['label']=='CashAndCashEquivalentsCashFlowStatement' for section in result['statements'].values() for row in section['rows'])


def test_standalone_pat_does_not_require_group_attribution_fields():
    raw=document().replace(b'>Consolidated<',b'>Standalone<').replace(b'>90000000<',b'>0<').replace(b'>10000000<',b'>0<')
    result=mapped(raw,{**META,'basis':'STANDALONE'})
    assert metric(result,'quarterly_income','Net Income')==100_000_000
    consolidated=mapped(raw.replace(b'>Standalone<',b'>Consolidated<'))
    assert not any(row['label'] in {'Net Income','Group Profit After Tax','Basic EPS','Diluted EPS'} for row in consolidated['statements']['quarterly_income']['rows'])
    assert metric(consolidated,'quarterly_income','Total Revenue')==1_000_000_000
    assert consolidated['statements']['quarterly_income']['period_metadata']['2026-09-30']['withheld_metrics']


def test_disagreeing_duration_contexts_are_withheld_but_independent_balances_survive():
    raw=document().replace(b'</x:xbrl>',b'<x:context id="duplicate"><x:entity><x:identifier scheme="test">1</x:identifier></x:entity><x:period><x:startDate>2026-07-01</x:startDate><x:endDate>2026-09-30</x:endDate></x:period></x:context><f:RevenueFromOperations contextRef="duplicate" unitRef="rupees" decimals="-3">2000000000</f:RevenueFromOperations></x:xbrl>')
    result=mapped(raw)
    assert 'quarterly_income' not in result['statements']
    assert 'quarterly_cash' not in result['statements']
    assert metric(result,'annual_balance','Total Assets')==500_000_000
    assert result['withheld_contexts'][0]['concepts']==['RevenueFromOperations']


def test_bse_plain_instance_requires_exact_scrip_and_isin_without_fabricating_nse_symbol():
    raw=document().replace(b'>TEST<',b'>NOTLISTED<').replace(b'</x:xbrl>',b'<f:ScripCode contextRef="q">123456</f:ScripCode></x:xbrl>')
    meta={**META,'exchange':'BSE','scrip_code':'123456'}
    result=mapped(raw,meta)
    assert result['source']=='BSE official structured · IND_AS'
    assert result['symbol']=='TEST'
    with pytest.raises(FilingReview,match='ISIN'):
        mapped(raw,{**meta,'scrip_code':'654321'})
    with pytest.raises(FilingReview,match='ISIN'):
        mapped(raw.replace(b'>INE144J01027<',b'>INE144J01019<'),meta)


def test_bse_metadata_never_treats_inline_html_as_plain_instance():
    from app.engines.data.jobs.import_official_financial_xbrl import bse_metadata
    with pytest.raises(FilingReview,match='inline-XBRL'):
        bse_metadata(b'<html xmlns="http://www.w3.org/1999/xhtml"/>',{}, {},'TEST')
    with pytest.raises(FilingReview,match='well-formed'):
        bse_metadata(b'<bad>',{}, {},'TEST')
