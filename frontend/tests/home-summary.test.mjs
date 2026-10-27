import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildMarketBrief } from '../src/lib/home-summary.ts';
import { feedHealth } from '../src/lib/home-health.ts';
import { usableBreadth } from '../src/lib/home-breadth.ts';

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
test('volatility is not a bullish/bearish market call and old VIX is excluded',()=>{
 const vix=quote('India VIX',7,'2026-10-23T10:30:00Z');
 const text=buildMarketBrief(overview,{...markets,india:[vix]}).join(' ');
 assert.match(text,/expected volatility rose, not a directional signal/);
 assert.doesNotMatch(buildMarketBrief(overview,{...markets,india:[{...vix,as_of:'2026-10-22T10:30:00Z'}]}).join(' '),/VIX/);
});
test('sector relative performance uses matching date and explicit 20-session period',()=>{
 const market={market_date:'2026-10-23',payload:{primary_leaders:[{index_name:'Nifty Auto',outperformance_pct:2}],primary_laggards:[{index_name:'Nifty IT',outperformance_pct:-3}]}};
 assert.match(buildMarketBrief({...overview,market},null).join(' '),/Over 20 completed sessions vs Nifty: Nifty Auto led by 2.00pp; Nifty IT lagged by 3.00pp/);
 assert.doesNotMatch(buildMarketBrief({...overview,market:{...market,market_date:'2026-10-22'}},null).join(' '),/Auto/);
});
test('health review never becomes current summary evidence',()=>{
 assert.deepEqual(buildMarketBrief(null,{...markets,futures:markets.futures.map(r=>({...r,health:{colour:'YELLOW',code:'REVIEW'}}))}),[]);
});
test('client fallback cannot invent green and failed refresh overrides retained green',()=>{
 assert.equal(feedHealth(quote('test',1)).colour,'YELLOW');
 assert.equal(feedHealth({...quote('test',1),price:null,status:'PENDING'}).colour,'YELLOW');
 assert.equal(feedHealth({...quote('test',1),price:null,status:'UNAVAILABLE'}).colour,'RED');
 assert.equal(feedHealth({...quote('test',1),health:{colour:'GREEN',label:'Updated',code:'UPDATED',detail:'latest close'}},true).colour,'YELLOW');
});
const now=Date.parse('2026-10-26T05:00:00Z');
const breadth={usable:true,is_market_open:true,status:'PARTIAL',cache_status:'READY',session_date:'2026-10-26',checked_at:'2026-10-26T05:00:00Z',as_of:'2026-10-26T04:59:59Z',advances:2,declines:1,unchanged:1,covered:4,universe:5};
test('current breadth replaces Friday counts without redating completed research',()=>{
 assert.equal(usableBreadth(breadth,false,now),true);
 const text=buildMarketBrief(overview,markets,breadth).join(' ');
 assert.match(text,/Current-session stock snapshots \(2026-10-26\): 2 advancing \/ 1 declining/);
 assert.doesNotMatch(text,/10 up \/ 20 down/);
 assert.equal(overview.price_as_of,'2026-10-23');
});
test('old, failed, incomplete counts and next-session snapshots fall back',()=>{
 for(const change of [{session_date:'2026-10-23'},{checked_at:'2026-10-26T04:55:00Z'},{as_of:'2026-10-26T05:01:00Z'},{covered:5},{cache_status:'STALE'},{is_market_open:false}]) assert.equal(usableBreadth({...breadth,...change},false,now),false);
 assert.equal(usableBreadth(breadth,true,now),false);
});
