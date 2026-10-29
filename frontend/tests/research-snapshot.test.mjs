import {test} from 'node:test';
import assert from 'node:assert/strict';
import {snapshotMetrics, rangePosition, quoteSession, simpleResearchSummary, ownershipPeriod, displayResearchDate} from '../src/lib/research-snapshot.ts';

const bars = Array.from({length:21},(_,i)=>({date:`2026-10-${String(i+1).padStart(2,'0')}`,open:100,high:110,low:90,close:i%2 ? 102 : 100,volume:i===20?2000:1000,state:'CONFIRMED'}));
test('volatility uses sample log returns and 252-day annualisation; volume excludes latest',()=>{
 const m=snapshotMetrics(bars);
 assert.ok(Math.abs(m.dailyVol - Math.log(1.02)*Math.sqrt(20/19)*100)<1e-9);
 assert.equal(m.annualVol,m.dailyVol*Math.sqrt(252));
 assert.equal(m.volumeRatio,2);
});
test('short history is not 52 weeks and developing bars do not enter metrics',()=>{
 const m=snapshotMetrics([...bars.slice(0,10),{...bars[20],close:1000,state:'DEVELOPING'}]);
 assert.equal(m.dailyVol,null);assert.equal(m.fullYear,false);assert.equal(m.close,102);
 assert.equal(rangePosition(100,100,100),null);
});
test('quote must carry matching session and trade timestamps, never fetch time alone',()=>{
 const now=Date.parse('2026-10-28T05:00:00Z');
 const q={status:'LIVE',ltp:100,retrieved_at:new Date(now).toISOString(),last_trade_time:String(now),session_timestamp:now-3600000,session_clock_state:'EXPECTED_OPEN'};
 assert.equal(quoteSession(q,now).isLive,true);
 assert.equal(quoteSession({...q,last_trade_time:String(now-86400000)},now),null);
 assert.equal(quoteSession(q,now+100000),null);
 assert.equal(quoteSession({...q,last_trade_time:null},now),null);
 assert.equal(quoteSession({...q,session_clock_state:'EXPECTED_CLOSED'},now).isLive,false);
});

test('plain summary preserves negative moves and actual volume differences without a trade verdict',()=>{
 assert.equal(simpleResearchSummary(.02,.64,51),'Price broadly flat (+0.02%); volume 36% below its usual level; price in the middle part of the day’s range.');
 assert.match(simpleResearchSummary(-2,1.5,10),/Price down 2.00%; volume 50% above.*lower/);
 assert.match(simpleResearchSummary(null,null,null),/Price change unavailable; volume comparison unavailable/);
 assert.match(simpleResearchSummary(.5,.999,80),/volume near its usual level/);
});

test('interim ownership reports are not mislabelled as quarters; dates share one format',()=>{
 assert.equal(ownershipPeriod('2026-07-08'),'Interim filing');
 assert.equal(ownershipPeriod('2026-09-30'),'Quarter-end');
 assert.equal(displayResearchDate('2026-10-28T14:00:00Z'),'28-10-2026');
 assert.equal(displayResearchDate(null),'Not supplied');
});
