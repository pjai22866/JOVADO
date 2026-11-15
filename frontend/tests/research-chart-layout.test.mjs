import {test} from 'node:test';
import assert from 'node:assert/strict';
import {researchPaneLayout,researchTimeframeRows} from '../src/lib/research-chart-layout.ts';

test('pane indices stay contiguous as optional data/RSI change',()=>{
  assert.equal(researchPaneLayout(true,true).volume,1);
  assert.equal(researchPaneLayout(true,true).rsi,2);
  assert.equal(researchPaneLayout(false,true).rsi,1);
  assert.equal(researchPaneLayout(true,false).rsi,null);
  assert.equal(researchPaneLayout(true,false).volume,1);
  assert.equal(researchPaneLayout(false,false).volume,null);
  assert.equal(researchPaneLayout(true,true,true).relativeStrength,3);
  assert.equal(researchPaneLayout(true,false,true).relativeStrength,2);
  assert.equal(researchPaneLayout(false,false,true).relativeStrength,1);
  assert.ok(researchPaneLayout(true,true).priceWeight > researchPaneLayout(true,true).volumeWeight);
});

test('five timeframe rows preserve bearish health and real zero RSI, not stale RSI',()=>{
  const report={reports:{trend:{timeframes:[{timeframe:'W',status:'READY',state:'BEARISH',health:{state:'HEALTHY'},confirmed_through:'2026-10-23',reason:null}]},rsi_momentum:{timeframes:[{timeframe:'W',status:'READY',rsi14:'0'},{timeframe:'D',status:'STALE',rsi14:50}]}}};
  const rows=researchTimeframeRows(report);
  assert.deepEqual(rows.map(r=>r.label),['1M','1W','1D','1H','15m']);
  assert.equal(rows[1].trend,'BEARISH');assert.equal(rows[1].health,'HEALTHY');assert.equal(rows[1].rsi,0);
  assert.equal(rows[2].rsi,null);assert.equal(rows[0].trend,null);
  assert.equal(researchTimeframeRows().length,5);
});
