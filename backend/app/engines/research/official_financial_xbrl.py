"""Conservative mapping of archived NSE XBRL instances to reported statements.

No inline-HTML transforms, inferred aliases, YTD subtraction, EPS corporate-
action approval, or crore/lakh multipliers are applied here. Unsupported facts
remain in the original archive. Every mapped value retains its fact context.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import io
import re
import xml.etree.ElementTree as ET

VERSION = 'nse-reported-xbrl-v5'
READABLE_VERSIONS = ('nse-reported-xbrl-v4', VERSION)
X = '{http://www.xbrl.org/2003/instance}'
D = '{http://xbrl.org/2006/xbrldi}'
NIL = '{http://www.w3.org/2001/XMLSchema-instance}nil'
INCOME = {
    'Total Revenue': ('RevenueFromOperations',), 'Total Income': ('Income',),
    'Other Income': ('OtherIncome',), 'Total Expenses': ('Expenses',),
    'Pretax Income': ('ProfitBeforeTax',), 'Tax Provision': ('TaxExpense',),
    'Interest Expense': ('FinanceCosts',),
    'Depreciation And Amortization': ('DepreciationDepletionAndAmortisationExpense',),
    'Group Profit After Tax': ('ProfitLossForPeriod',),
    'Diluted EPS': ('DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations',),
    'Basic EPS': ('BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations',),
}
BALANCE = {
    'Total Assets': ('Assets',), 'Stockholders Equity': ('EquityAttributableToOwnersOfParent',),
    'Total Equity Including Minority Interest': ('Equity',),
    'Total Liabilities Net Minority Interest': ('Liabilities',),
    'Equity And Liabilities': ('EquityAndLiabilities',),
    'Current Assets': ('CurrentAssets',), 'Current Liabilities': ('CurrentLiabilities',),
    'Long Term Debt': ('BorrowingsNoncurrent',), 'Current Debt': ('BorrowingsCurrent',),
    'Cash And Cash Equivalents': ('CashAndCashEquivalents',),
}
CASH = {
    'Operating Cash Flow': ('CashFlowsFromUsedInOperatingActivities',),
    'Investing Cash Flow': ('CashFlowsFromUsedInInvestingActivities',),
    'Financing Cash Flow': ('CashFlowsFromUsedInFinancingActivities',),
    'Changes In Cash': ('IncreaseDecreaseInCashAndCashEquivalents',),
}
SUPPORTED_CONCEPTS = {concept for table in (INCOME,BALANCE,CASH) for concepts in table.values() for concept in concepts} | {
    'ProfitOrLossAttributableToOwnersOfParent', 'ProfitOrLossAttributableToNonControllingInterests',
    'ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates',
    'DilutedEarningsPerShareAfterExtraordinaryItems', 'BasicEarningsPerShareAfterExtraordinaryItems', 'InterestExpended',
}


class FilingReview(ValueError):
    pass


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _schema(tag):
    return bool(re.fullmatch(r'\{http://(?:www\.sebi\.gov\.in/xbrl/\d{4}-\d{2}-\d{2}/in-capmkt|www\.bseindia\.com/xbrl/fin/\d{4}-\d{2}-\d{2}/in-bse-fin)\}.+', tag))


def _months(start, end):
    if start.day != 1:
        return None
    following = end + timedelta(days=1)
    if following.day != 1:
        return None
    return (following.year-start.year)*12 + following.month-start.month


def normalize_instance(raw, metadata, *, expected_isin, checksum, now=None):
    now = now or datetime.now(timezone.utc)
    symbol = metadata['symbol']
    if len(raw) > 8*1024*1024 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise FilingReview('Unsupported XML declarations or size')
    namespaces = {}
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(raw), events=['start-ns']):
        if prefix in namespaces and namespaces[prefix] != uri:
            raise FilingReview('Rebound namespace requires review')
        namespaces[prefix] = uri
    root = ET.fromstring(raw)
    if root.tag != X+'xbrl':
        raise FilingReview('Only an XBRL instance is supported')
    nodes = [node for node in root if _schema(node.tag)]
    def texts(name):
        return {(node.text or '').strip() for node in nodes if _local(node.tag) == name and node.get(NIL) not in ('true', '1')}
    def one(name):
        values = texts(name)
        if len(values) != 1:
            raise FilingReview(f'Ambiguous or missing {name}')
        return next(iter(values))
    legacy = all('www.bseindia.com/xbrl/fin/' in node.tag for node in nodes)
    isin_values = texts('ISIN')
    identity_source = 'XBRL_ISIN'
    if not isin_values and legacy:
        # Old NSE-generated BSE instances omit ISIN. Accept only the ISIN
        # explicitly supplied by that archived exchange-index record.
        isin_values = {metadata.get('original',{}).get('isin')}
        identity_source = 'ARCHIVED_EXCHANGE_INDEX_ISIN'
    exchange=metadata.get('exchange','NSE')
    if exchange not in {'NSE','BSE'}:raise FilingReview('Unsupported source exchange')
    if exchange=='BSE':
        symbol_matches=texts('Symbol') <= {symbol,'NOTLISTED',''} and one('ScripCode')==str(metadata.get('scrip_code'))
        identity_source='ARCHIVED_BSE_EXACT_SEARCH_CODE_AND_XBRL_ISIN'
    else:symbol_matches=one('Symbol')==symbol
    if not symbol_matches or isin_values != {expected_isin} or not re.fullmatch(r'IN[A-Z0-9]{10}', expected_isin):
        raise FilingReview('Exact symbol and current official ISIN must match; historical changes need review')
    basis = one('NatureOfReportStandaloneConsolidated').upper()
    if basis != metadata['basis'] or basis not in {'CONSOLIDATED', 'STANDALONE'}:
        raise FilingReview('Filing and selected reporting basis disagree')
    if one('DescriptionOfPresentationCurrency') != 'INR':
        raise FilingReview('Only explicit INR statements are mapped by this adapter')
    approval = texts('DateOfBoardMeetingWhenFinancialResultsWereApproved')
    if len(approval)==1:
        reported_on = date.fromisoformat(next(iter(approval)))
        disclosure_date_source = 'REPORTED_BOARD_APPROVAL'
    elif not approval and legacy and metadata.get('published'):
        reported_on = date.fromisoformat(metadata['published'][:10])
        disclosure_date_source = 'EXCHANGE_PUBLICATION_NOT_BOARD_APPROVAL'
    else:
        raise FilingReview('Ambiguous or missing approval/disclosure date')
    report_end = date.fromisoformat(metadata['period'])
    if not report_end <= reported_on <= now.date():
        raise FilingReview('Reporting/authorization date mismatch')
    fiscal_end = date.fromisoformat(one('DateOfEndOfFinancialYear'))
    fiscal_start = date.fromisoformat(one('DateOfStartOfFinancialYear'))
    contexts, seen_contexts, entities = {}, set(), set()
    for context in root.findall(X+'context'):
        cid = context.get('id')
        if not cid or cid in seen_contexts:
            raise FilingReview('Invalid or duplicate context')
        seen_contexts.add(cid)
        if context.find('.//'+D+'explicitMember') is not None or context.find('.//'+D+'typedMember') is not None or context.find(X+'scenario') is not None or context.find('.//'+X+'segment') is not None:
            continue  # Never treat segment, owner or other dimensional slices as company totals.
        identifiers = tuple((node.get('scheme'),node.text) for node in context.findall(X+'entity/'+X+'identifier'))
        if not identifiers:
            raise FilingReview('Missing entity identity')
        entities.add(identifiers)
        if len(entities) > 1:
            raise FilingReview('Multiple entities in company-total contexts')
        period = context.find(X+'period')
        if period is None:
            continue
        instant = period.findtext(X+'instant')
        start, end = period.findtext(X+'startDate'), period.findtext(X+'endDate')
        if instant:
            end_date = date.fromisoformat(instant)
            contexts[cid] = {'start': None, 'end': end_date, 'months': None, 'instant': True}
        elif start and end:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
            contexts[cid] = {'start': first, 'end': last, 'months': _months(first,last), 'instant': False}
        if cid in contexts and contexts[cid]['end'] > report_end:
            del contexts[cid]
    period_conflicts=[]
    if legacy:
        for cid in ('OneD','FourD'):
            def legacy_field(tag):
                values={(node.text or '').strip() for node in nodes if _local(node.tag)==tag and node.get('contextRef')==cid}
                return next(iter(values)) if len(values)==1 else None
            start,end,declared_basis=(legacy_field(tag) for tag in ('DateOfStartOfReportingPeriod','DateOfEndOfReportingPeriod','NatureOfReportStandaloneConsolidated'))
            if cid in seen_contexts:
                context=contexts.get(cid)
                if context and ((start and date.fromisoformat(start)!=context['start'])
                                or (end and date.fromisoformat(end)!=context['end'])
                                or (declared_basis and declared_basis.upper()!=basis)):
                    period_conflicts.append({'contexts':[cid],
                        'reason':'Legacy reporting-date/basis facts contradict the XBRL context; no period inferred',
                        'concepts':['DateOfStartOfReportingPeriod','DateOfEndOfReportingPeriod','NatureOfReportStandaloneConsolidated']})
                    del contexts[cid]
                continue
            if start and end and declared_basis and declared_basis.upper()==basis:
                first,last=date.fromisoformat(start),date.fromisoformat(end)
                if last<=report_end:
                    contexts[cid]={'start':first,'end':last,'months':_months(first,last),'instant':False,
                                   'recovered_from_explicit_legacy_period_facts':True}
    if 'OneD' in contexts and contexts['OneD']['end']!=report_end:
        raise FilingReview('Current filing period and selected exchange period disagree')
    def qname(text):
        prefix, name = text.split(':', 1) if ':' in text else ('', text)
        return namespaces.get(prefix), name
    units = {}
    for unit in root.findall(X+'unit'):
        uid = unit.get('id')
        if not uid or uid in units:
            raise FilingReview('Invalid or duplicate unit')
        measure = unit.findtext(X+'measure')
        if measure and qname(measure) == ('http://www.xbrl.org/2003/iso4217', 'INR'):
            units[uid] = 'INR'
        divide = unit.find(X+'divide')
        if divide is not None:
            numerator = divide.findtext(X+'unitNumerator/'+X+'measure')
            denominator = divide.findtext(X+'unitDenominator/'+X+'measure')
            if numerator and denominator and qname(numerator) == ('http://www.xbrl.org/2003/iso4217','INR') and qname(denominator) == ('http://www.xbrl.org/2003/instance','shares'):
                units[uid] = 'INR_PER_SHARE'
    facts = defaultdict(dict)
    for node in nodes:
        cid, tag = node.get('contextRef'), _local(node.tag)
        if tag not in SUPPORTED_CONCEPTS:
            continue  # Unmapped disclosures remain in raw evidence, never statement inputs.
        if cid not in contexts or node.get(NIL) in ('true','1') or not node.get('unitRef'):
            continue
        if node.get('scale') is not None:
            raise FilingReview('Inline scaling is not supported for instance facts')
        unit = units.get(node.get('unitRef'))
        if unit is None:
            continue
        try:
            value = Decimal((node.text or '').strip())
        except InvalidOperation as exc:
            raise FilingReview('Invalid numeric lexical value') from exc
        if not value.is_finite() or abs(value) > Decimal('1e24'):
            raise FilingReview('Nonfinite or oversized value')
        decimals = node.get('decimals')
        if decimals != 'INF' and (not decimals or not re.fullmatch(r'-?\d{1,2}',decimals) or not -18 <= int(decimals) <= 18):
            raise FilingReview('Numeric precision needs review')
        fact = {'value': value, 'unit': unit, 'concept': node.tag, 'context_id': cid, 'decimals': decimals,
                'raw_value': node.text, 'source_url': metadata['url'], 'report_sha256': checksum}
        old = facts[cid].get(tag)
        if old and (old['value'] != value or old['unit'] != unit or old['decimals'] != decimals):
            raise FilingReview(f'Conflicting duplicate fact: {tag} ({cid})')
        facts[cid][tag] = fact
    # Conflicting company-total contexts make their duration/instant unusable.
    # Preserve independent periods and statements instead of discarding them.
    context_groups=defaultdict(list)
    for cid,context in contexts.items():
        context_groups[(context['instant'],context['start'],context['end'])].append(cid)
    blocked_contexts=set();withheld_contexts=list(period_conflicts)
    for group in context_groups.values():
        observed={};conflicts=set()
        for cid in group:
            for tag,fact in facts[cid].items():
                current=(fact['value'],fact['unit'])
                if tag in observed and observed[tag]!=current:conflicts.add(tag)
                observed[tag]=current
        if conflicts:
            blocked_contexts.update(group)
            withheld_contexts.append({'contexts':group,'reason':'Company totals disagree for identical reported dates','concepts':sorted(conflicts)})
    annual_ends={context['end'] for cid,context in contexts.items() if cid not in blocked_contexts and context['months']==12
                 and (context['start'].month,context['start'].day)==(fiscal_start.month,fiscal_start.day)}
    statements = {}
    mapped = defaultdict(dict)
    def value(facts_for_context, tag):
        return facts_for_context.get(tag)
    def check_sum(fs, total, parts):
        terms = [fs.get(tag) for tag in [total,*parts]]
        if not all(terms):
            return
        tolerance = sum(Decimal(0) if item['decimals']=='INF' else Decimal(10)**(-int(item['decimals']))/2 for item in terms)
        if abs(terms[0]['value'] - sum(item['value'] for item in terms[1:])) > max(tolerance,Decimal('0.01')):
            raise FilingReview(f'Reported reconciliation fails: {total}')
    for cid, context in contexts.items():
        fs = facts[cid]
        if not fs or cid in blocked_contexts:
            continue
        withheld_metrics=[]
        period = context['end'].isoformat()
        if context['instant']:
            sections = ['quarterly_balance']
            # Some exchange files put the interim reporting end in the
            # financial-year-end header. Require an actual twelve-month
            # statement context before calling this an annual balance sheet.
            if context['end'] in annual_ends:
                sections.append('annual_balance')
            mappings = BALANCE.copy()
            if basis == 'STANDALONE':
                mappings['Stockholders Equity'] = ('Equity',)
            check_sum(fs,'Assets',['Equity','Liabilities'])
        else:
            months = context['months']
            if months not in {3,6,9,12}:
                continue
            if months in {6,9,12} and (context['start'].month,context['start'].day) != (fiscal_start.month,fiscal_start.day):
                continue
            prefix = 'annual' if months == 12 else 'quarterly' if months == 3 else 'cumulative'
            mappings = {**INCOME, **CASH}
            mappings['Net Income'] = ('ProfitOrLossAttributableToOwnersOfParent',) if basis == 'CONSOLIDATED' else ('ProfitLossForPeriod',)
            if 'BANKING' in metadata['url'].upper():
                mappings['Net Income'] = ('ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates',)
                mappings['Diluted EPS'] = ('DilutedEarningsPerShareAfterExtraordinaryItems',)
                mappings['Basic EPS'] = ('BasicEarningsPerShareAfterExtraordinaryItems',)
                mappings['Interest Expense'] = ('InterestExpended',)
            if basis == 'CONSOLIDATED':
                try:check_sum(fs,'ProfitLossForPeriod',['ProfitOrLossAttributableToOwnersOfParent','ProfitOrLossAttributableToNonControllingInterests'])
                except FilingReview:
                    withheld_metrics=['Net Income','Group Profit After Tax','Basic EPS','Diluted EPS']
            sections = [prefix+'_income',prefix+'_cash']
        for section in sections:
            selected = BALANCE.keys() if section.endswith('balance') else CASH.keys() if section.endswith('cash') else [label for label in mappings if label not in CASH]
            for label in selected:
                if label in withheld_metrics:continue
                fact = next((value(fs,tag) for tag in mappings[label] if value(fs,tag)),None)
                if fact is None or fact['unit'] != ('INR_PER_SHARE' if label.endswith('EPS') else 'INR'):
                    continue
                entry = mapped[section].setdefault(period, {'values': {}, 'facts': {}, 'context': context,'withheld_metrics':withheld_metrics})
                if label in entry['values'] and entry['values'][label] != float(fact['value']):
                    raise FilingReview('Multiple company totals disagree for a statement period')
                entry['values'][label] = float(fact['value'])
                entry['facts'][label] = {key: item for key,item in fact.items() if key != 'value'}
    for section, periods in mapped.items():
        ordered = sorted(periods, reverse=True)
        labels = sorted({label for entry in periods.values() for label in entry['values']})
        rows = [{'label': label,'unit':'INR_PER_SHARE' if label.endswith('EPS') else 'INR', 'values':[periods[p]['values'].get(label) for p in ordered]} for label in labels]
        period_metadata = {}
        for p in ordered:
            context = periods[p]['context']
            kind = 'INSTANT' if context['instant'] else 'ANNUAL' if context['months']==12 else 'DISCRETE_QUARTER' if context['months']==3 else 'CUMULATIVE_YTD'
            period_metadata[p] = {'period_kind':kind,'start_date':context['start'].isoformat() if context['start'] else None,
                'eps_comparable':False, 'fact_provenance':periods[p]['facts'], 'mapping_version':VERSION,
                'identity_reference':identity_source,'disclosure_date_source':disclosure_date_source,
                'withheld_metrics':periods[p]['withheld_metrics'],
                'context_recovered_from_explicit_legacy_dates':context.get('recovered_from_explicit_legacy_period_facts',False),
                'review_note':('Profit attribution does not reconcile; profit and EPS metrics are withheld. ' if periods[p]['withheld_metrics'] else '')+'Reported concepts, exact identity, units, dates and available arithmetic reconciliations checked. EPS split/bonus comparability and shares outstanding are not approved.'}
        statements[section] = {'status':'READY','periods':ordered,'rows':rows,'period_metadata':period_metadata}
    if not statements:
        raise FilingReview('No supported company-level statement facts')
    original = metadata.get('original',{})
    ind_as = 'INDAS_' in metadata['url'].upper() or str(original.get('indAs','')).upper().startswith('IND-AS')
    standard = 'IND_AS' if ind_as else None
    family = 'IND_AS' if standard else 'BANKING_UNDECLARED_STANDARD' if 'BANKING' in metadata['url'].upper() else 'UNDECLARED_STANDARD'
    return {'symbol':symbol,'source':f'{exchange} official structured · {family}', 'source_url':metadata['url'],
        'basis':basis,'currency':'INR','accounting_standard':standard,'reported_on':reported_on.isoformat(),
        'retrieved_at':now.isoformat(),'report_sha256':checksum,'statements':statements,
        'normalization_version':VERSION,'mapping_status':'REPORTED_FACTS_MAPPED_CHECKED', 'withheld_contexts':withheld_contexts,
        'limitations':['Mapped source facts are not an independent audit opinion.','EPS corporate-action comparability and share-count currency remain unapproved.','Unsupported namespaces, units, dimensions or identities are withheld.'],
        'fiscal_year_start':fiscal_start.isoformat()}
