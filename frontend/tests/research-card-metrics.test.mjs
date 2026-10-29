import {test} from 'node:test';
import assert from 'node:assert/strict';
import {financialCardMetrics, comparableGrowth, verifiedFuturesCard, futuresTrendAlignment, adverseMove} from '../src/lib/research-card-metrics.ts';

const statement=(periods,rows)=>({status:'READY',periods,rows:Object.entries(rows).map(([label,values])=>({label,values})),reason:null});
test('quarterly YoY uses the matching year-ago period, never adjacent quarter or missing quarter',()=>{
 const data={statements:{quarterly_income:statement(['2026-06-30','2026-03-31','2025-06-30'],{'Total Revenue':[120,90,100],'Net Income':[10,-5,8],'Operating Income':[24,9,10]})}};
 const m=financialCardMetrics(data);
 assert.ok(Math.abs(m.revenueGrowth-20)<1e-9); assert.equal(m.profitGrowth,25);assert.equal(m.margin,20);assert.equal(m.marginChange,10);assert.equal(m.priorQuarter,'2025-06-30');
 data.statements.quarterly_income.periods=['2026-06-30','2026-03-31','2025-09-30'];
 assert.equal(financialCardMetrics(data).revenueGrowth,null);
 assert.equal(comparableGrowth(10,-5),null);assert.equal(comparableGrowth(10,0),null);assert.equal(comparableGrowth(0,5),-100);
});
test('financial summary preserves real zero, null and separate annual periods without cash-flow synthesis',()=>{
 const m=financialCardMetrics({statements:{quarterly_income:statement(['2026-06-30'],{'Total Revenue':[0],'Net Income':[null]}),annual_cash:statement(['2026-03-31'],{'Operating Cash Flow':[0]}),annual_balance:statement(['2026-03-31','2025-03-31'],{'Total Debt':[20,30]})}});
 assert.equal(m.operatingCash,0);assert.equal(m.freeCash,null);assert.equal(m.cashPeriod,'2026-03-31');assert.equal(m.quarter,'2026-06-30');assert.equal(m.previousDebt,30);assert.equal(m.margin,null);
 assert.equal(financialCardMetrics(null).revenue,null);
});
test('F&O changes require one identified dated confirmed contract; stale or mismatched evidence stays unavailable',()=>{
 const fno={futures:{confirmed_date:'2026-10-28',buildup:{status:'READY',contract_id:'STOCK:NOV',expiry:'2026-11-24',previous_date:'2026-10-27',current_date:'2026-10-28',futures_price_change_pct:'0',open_interest_change_pct:'3',positioning:'MIXED'}}};
 assert.equal(verifiedFuturesCard(fno).price,0);assert.equal(verifiedFuturesCard(fno).oi,3);
 fno.futures.buildup.status='STALE';assert.equal(verifiedFuturesCard(fno).oi,null);
 fno.futures.buildup.status='READY';fno.futures.buildup.current_date='2026-10-23';assert.equal(verifiedFuturesCard(fno).verified,false);
 assert.equal(verifiedFuturesCard().positioning,null);
});
test('futures alignment distinguishes bearish confirmation, conflicts, neutral and unavailable trend',()=>{
 assert.equal(futuresTrendAlignment('SHORT_BUILDUP',{status:'READY',state:'BEARISH'}),'Confirms');
 assert.equal(futuresTrendAlignment('SHORT_COVERING',{status:'READY',state:'BEARISH'}),'Contradicts');
 assert.equal(futuresTrendAlignment('MIXED',{status:'READY',state:'BULLISH'}),'Neutral');
 assert.equal(futuresTrendAlignment('LONG_BUILDUP',{status:'STALE',state:'BULLISH'}),'Unavailable');
});

test('adverse movement magnitudes are displayed as downside, never positive return',()=>{assert.equal(adverseMove(7.03),'−7.03%');assert.equal(adverseMove(-3),'−3.00%');assert.equal(adverseMove(0),'0.00%');assert.equal(adverseMove(null),'Unavailable');});

test('financial source comparison aligns periods, preserves zero and refuses currency mismatch',async()=>{
  const {compareFinancialSources}=await import('../src/lib/research-card-metrics.ts');
  const a={currency:'INR',statements:{annual_income:{periods:['2026-03-31','2025-03-31'],rows:[{label:'Net Income',values:[0,100]}]}}};
  const b={currency:'INR',statements:{annual_income:{periods:['2025-03-31','2024-03-31'],rows:[{label:'Net Income',values:[90,999]}]}}};
  const compared=compareFinancialSources(a,b);
  assert.equal(compared.compared,1);
  assert.deepEqual(compared.differences,[{section:'annual_income',period:'2025-03-31',label:'Net Income',selected:100,reference:90}]);
  assert.equal(compareFinancialSources(a,{...b,currency:'USD'}).currencyMatches,false);
  b.statements.annual_income.periods=['2026-03-31'];b.statements.annual_income.rows[0].values=[1];
  assert.equal(compareFinancialSources(a,b).differences[0].selected,0);
});
