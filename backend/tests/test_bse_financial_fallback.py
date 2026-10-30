import pytest
from app.engines.data.jobs import collect_bse_financial_fallback as job

MATCH={'ID':'ABBOTINDIA','scripcode':500488,'ISIN':'INE358A01014'}
HTML=b'''<html><body><ix:nonNumeric name="in-capmkt:ScripCode" contextRef="a">500488</ix:nonNumeric>
<ix:nonNumeric name="in-capmkt:ISIN" contextRef="a">INE358A01014</ix:nonNumeric>
<ix:nonNumeric name="in-capmkt:Symbol" contextRef="a">NOTLISTED</ix:nonNumeric>
<ix:nonFraction name="in-ca:Revenue" contextRef="a" unitRef="INR" decimals="-7">0</ix:nonFraction>
<xbrli:context id="a"><xbrli:period><xbrli:startDate>2026-04-01</xbrli:startDate><xbrli:endDate>2026-06-30</xbrli:endDate></xbrli:period></xbrli:context></body></html>'''


def test_exact_symbol_code_isin_identity_no_name_guessing():
    assert job.identity([MATCH],'ABBOTINDIA')==MATCH
    with pytest.raises(ValueError):job.identity([{**MATCH,'ID':'ABBOTT'}],'ABBOTINDIA')
    with pytest.raises(ValueError):job.identity([MATCH,{**MATCH,'scripcode':500489}],'ABBOTINDIA')


def test_inline_data_keeps_zero_units_and_bse_only_identity_without_normalisation():
    parsed=job.parse(HTML,MATCH)
    assert parsed['reported_nse_symbols']==['NOTLISTED']
    assert parsed['facts'][-1]['text']=='0' and parsed['facts'][-1]['attributes']['decimals']=='-7'
    assert parsed['review_status']=='NOT_REVIEWED' and not parsed['normalised_statement_import']
    with pytest.raises(ValueError):job.parse(HTML,{**MATCH,'ISIN':'INE000000000'})


def test_file_selection_deduplicates_and_prefers_consolidated_with_no_pdf():
    data=[{'Scrip_cd':500488,'XMLName':'a.html','Consol_XMLName':'b.html','Fld_CreateDate':'2026-08-01'},
          {'Scrip_cd':500488,'XMLName':'a.html','Consol_XMLName':'b.html','Fld_CreateDate':'2026-08-01'},
          {'Scrip_cd':500488,'XMLName':'old.pdf','Consol_XMLName':None,'Fld_CreateDate':'2020-08-01'},
          {'Scrip_cd':999999,'XMLName':'wrong.html'}]
    links=job.report_links(data,MATCH)
    assert len(links)==1 and links[0]['basis']=='CONSOLIDATED' and links[0]['url'].endswith('/b.html')
    assert not job.allowed('https://www.bseindia.com.evil.example/XBRLFILES/a.html')
    assert not job.allowed('https://www.bseindia.com/XBRLFILES/a.pdf')
