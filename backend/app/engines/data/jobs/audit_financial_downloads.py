"""Inventory original download evidence separately from reviewed metric coverage."""
import csv
from collections import Counter,defaultdict
from datetime import date
import json
import re
import sqlite3

from app.engines.data.jobs import collect_official_financial_history as source
from app.engines.data.jobs.complete_financial_downloads import cached_rows,renamed_equities,renamed_instruments
from app.engines.research.financial_history import archive_root


def inventory(root,today):
    coverage=json.loads((root/'structured-period-coverage.json').read_text())
    etfs={r['Symbol'] for r in csv.DictReader((root/'verification-2026-10-30/official-etf-list.csv').read_text().splitlines())}
    etfs.update(renamed_instruments(root,today,etfs));index_rows=cached_rows(root)
    renames=renamed_equities(root,today,{r['symbol'] for r in index_rows if source.allowed(r['url'])})
    docs=[];states={};known=defaultdict(set);present=defaultdict(set);files=Counter();formats=Counter();unavailable=[]
    for row in index_rows:known[row['symbol']].add(row['period'])
    for filename,exchange in [('official-structured.sqlite3','NSE'),('official-bse.sqlite3','BSE')]:
        db=sqlite3.connect(f'file:{root/filename}?mode=ro',uri=True);db.row_factory=sqlite3.Row
        rows=[dict(r) for r in db.execute('SELECT * FROM documents')];states[exchange]=dict(Counter(r['state'] for r in rows))
        for row in rows:
            metadata=json.loads(row['metadata'] or '{}');period=row.get('period')
            if not period:
                code=metadata.get('original',{}).get('quarter_code','')
                m=re.fullmatch(r'([JSDM])[QCNH](\d{4})-(\d{4})',code)
                if m:
                    month={'J':'06-30','S':'09-30','D':'12-31','M':'03-31'}[m[1]]
                    period=f'{m[3] if m[1]=="M" else m[2]}-{month}'
            if row['artifact_path']:
                files[row['symbol']]+=1
                if period:present[row['symbol']].add(period)
                formats[metadata.get('format') or exchange+'_STRUCTURED_ORIGINAL']+=1
            elif row['state']!='QUEUED':
                unavailable.append({'exchange':exchange,'symbol':row['symbol'],'period':period,'url':row['url'],
                                    'state':row['state'],'reason':row['reason']})
        docs.extend(rows);db.close()
    output=[]
    for item in coverage:
        symbol=item['symbol'];current,chain=renames.get(symbol,(symbol,[]))
        available=present[symbol]|present[current];refs=known[symbol]|known[current]
        targets=set(item['target_quarters']+item['annual_index_periods']);missing=targets-available
        count=files[symbol]+(files[current] if current!=symbol else 0)
        classification='ETF_EXCLUDED' if symbol in etfs else 'IDENTITY_OR_INSTRUMENT_REVIEW' if item['instrument_review'] and not chain else 'COMPANY_HISTORY'
        output.append({'symbol':symbol,'archive_symbol':current,'classification':classification,'original_file_records':count,
                       'target_periods_with_original_evidence':len(targets&available),'target_periods_without_original_evidence':len(missing),
                       'missing_periods_with_checked_index_reference':'|'.join(sorted(missing&refs)),
                       'periods_without_checked_index_reference':'|'.join(sorted(missing-refs)),
                       'missing_target_periods':'|'.join(sorted(missing)),
                       'calculation_coverage':'NOT_CERTIFIED_BY_DOWNLOAD','rename_calculation_alias_approved':False})
    report={'checked_at':source.now(),'instrument_rows':len(output),'original_file_records':sum(files.values()),
            'source_states':states,'formats':dict(formats),'queued':sum(s.get('QUEUED',0) for s in states.values()),
            'classification':dict(Counter(x['classification'] for x in output)),
            'company_instruments_with_originals':sum(x['classification']=='COMPANY_HISTORY' and x['original_file_records']>0 for x in output),
            'company_instruments_without_originals':[x['symbol'] for x in output if x['classification']=='COMPANY_HISTORY' and not x['original_file_records']],
            'unavailable_url_records':len(unavailable),
            'unavailable_urls_without_any_period_alternative':sum(not r['period'] or r['period'] not in present[r['symbol']] for r in unavailable),
            'financial_calculation_readiness':'NOT_CERTIFIED_BY_DOWNLOAD',
            'scope':'Original evidence by exchange-index period, across separately archived bases. No claim of complete statements or all-history availability. No-reference targets can include pre-listing, SME non-quarterly or unfiled periods.'}
    with (root/'official-download-inventory.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(output[0]));writer.writeheader();writer.writerows(output)
    if unavailable:
        with (root/'official-unavailable-downloads.csv').open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(unavailable[0]));writer.writeheader();writer.writerows(unavailable)
    source.write_json(root/'official-download-inventory.json',report)
    return report


if __name__=='__main__':print(json.dumps(inventory(archive_root(),date.today()),indent=2))
