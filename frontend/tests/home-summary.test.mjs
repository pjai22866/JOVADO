import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildMarketBrief } from '../src/lib/home-summary.ts';

const quote=(name,change,as_of='2026-10-23T20:00:00Z')=>({name,price:100,change_pct:change,status:'DELAYED_SNAPSHOT',as_of});
const markets={cache_status:'READY',futures:[quote('S&P 500 futures',-.5),quote('Nasdaq 100 futures',-.2)],commodities:[]};
const overview={price_as_of:'2026-10-23',breadth:{covered:30,advances:10,declines:20},fii_dii:[]};
test('nothing available means no fabricated summary',()=>assert.deepEqual(buildMarketBrief(null,null),[]));
test('negative futures are described directly, not zero of N positive',()=>{
 const text=buildMarketBrief(overview,markets).join(' ');
 assert.match(text,/snapshots were lower/);assert.match(text,/S&P -0.50%/);assert.doesNotMatch(text,/0\/|positive|0 out of/);
});
test('stale cache and unavailable quotes cannot enter the brief',()=>{
 assert.deepEqual(buildMarketBrief(null,{...markets,cache_status:'STALE'}),[]);
 assert.deepEqual(buildMarketBrief(null,{...markets,futures:markets.futures.map(r=>({...r,status:'UNAVAILABLE'}))}),[]);
});
test('different global sessions are not one sentiment judgement',()=>{
 assert.deepEqual(buildMarketBrief(null,{...markets,futures:[markets.futures[0],quote('Dow futures',1,'2026-10-22T20:00:00Z')]}),[]);
});
test('old institutional report is not described as the latest cash session',()=>{
 const old={...overview,fii_dii:[{date:'2026-10-22',fii_net:500,dii_net:-100}]};
 assert.doesNotMatch(buildMarketBrief(old,null).join(' '),/FII/);
 const current={...old,fii_dii:[{...old.fii_dii[0],date:'2026-10-23'}]};
 assert.match(buildMarketBrief(current,null).join(' '),/FII bought net ₹500 Cr; DII sold net ₹100 Cr/);
});
test('zero or immaterial commodity moves are not filler',()=>{
 assert.deepEqual(buildMarketBrief(null,{...markets,futures:[],commodities:[quote('WTI futures',0)]}),[]);
});
