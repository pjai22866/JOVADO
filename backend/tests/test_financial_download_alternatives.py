import pytest

from app.engines.data.jobs import recover_financial_details as html
from app.engines.data.jobs.recover_financial_json import check_details,parameters


def test_html_alternatives_are_only_explicit_exchange_financial_paths():
    assert html.allowed('https://nsearchives.nseindia.com/corporate/ixbrl/result.html')
    assert not html.allowed('https://nsearchives.nseindia.com.evil.test/corporate/ixbrl/result.html')
    assert not html.allowed('https://nsearchives.nseindia.com/corporate/other.pdf')
    assert not html.allowed('https://user:pass@nsearchives.nseindia.com/corporate/ixbrl/result.html')


def test_detail_parameters_come_from_official_index_fields_not_invented_links():
    row={'route':'legacy-equities-Quarterly-2022','original':{'params':'official-token','seqNumber':'123','industry':'-','format':'New'}}
    assert parameters(row)['params']=='official-token'
    assert parameters(row)['seq_id']=='123'
    assert parameters({'route':row['route'],'original':{}}) is None
    sme={**row,'route':'legacy-sme-Annual-2022','original':{**row['original'],'symbol':'ABC','toDate':'31-Mar-2022'}}
    assert parameters(sme)['index']=='sme' and parameters(sme)['to_date']=='31-Mar-2022'


def test_empty_or_wrong_period_response_cannot_be_archived_as_expected_period():
    with pytest.raises(ValueError):check_details({'resultsData':None},'2022-03-31')
    with pytest.raises(ValueError):check_details({'resultsData':{'re_income':'10'},'periodEndDT':'30-Jun-2022'},'2022-03-31')
    assert check_details({'resultsData':{'re_income':'0'},'periodEndDT':'31-Mar-2022'},'2022-03-31')=='RETURNED_PERIOD_MATCHES_INDEX'
    assert check_details({'resultsData':{'re_income':'0'},'periodEndDT':None},'2022-03-31')=='RETURNED_PERIOD_UNVERIFIED_INDEX_ONLY'
