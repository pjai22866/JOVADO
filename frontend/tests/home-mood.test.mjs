import {test} from 'node:test';
import assert from 'node:assert/strict';
import {assessMarketMood, currentMoodQuote, indiaSessionDate, liveMoodInput, MARKET_MOOD_COVERAGE} from '../src/lib/home-mood.ts';
import {buildLiveMarketBrief} from '../src/lib/home-summary.ts';

const now=Date.parse('2026-10-26T05:00:00Z');
const quote=(name,change=1,extra={})=>({name,price:100,change_pct:change,status:'SNAPSHOT',as_of:'2026-10-26T04:59:55Z',health:{colour:'GREEN',code:'UPDATED'},...extra});
const base=()=>({session_date:'2026-10-26',usable:true,cache_status:'READY',is_market_open:true,checked_at:'2026-10-26T04:59:59Z',as_of:'2026-10-26T04:59:58Z',breadth:{advances:60,declines:30,unchanged:10,covered:100,universe:150},nifty:quote('Nifty 50',.5),sectors:[quote('Nifty IT',1.2),quote('Nifty Pharma',.8),quote('Nifty Auto',-.5)]});

test('positive and defensive labels mean sign alignment, not confidence',()=>{
 const positive=assessMarketMood(base(),now);
 assert.equal(positive.state,'STRONG');assert.equal(positive.label,'Positive alignment');
 assert.equal(positive.advance_share,60/90);assert.equal(positive.coverage.partial,true);
 assert.match(positive.scope,/not exchange-wide/);assert.match(positive.methodology,/No weighted score/);
 const down=base();down.breadth={...down.breadth,advances:30,declines:60};down.nifty.change_pct=-.5;down.sectors.forEach(row=>row.change_pct=-Math.abs(row.change_pct));
 assert.equal(assessMarketMood(down,now).state,'WEAK');
});
test('a rising Nifty with falling broad participation is mixed, not positive',()=>{
 const value=base();value.breadth={...value.breadth,advances:30,declines:60};
 const mood=assessMarketMood(value,now);assert.equal(mood.state,'MIXED');
 assert.match(buildLiveMarketBrief(mood,value,null,now)[0],/advance is concentrated rather than broad-based/);
});
test('flat sector majority cannot be called broad positive alignment',()=>{
 const value=base();value.sectors=[quote('Nifty IT',1),quote('Nifty Pharma',0),quote('Nifty Auto',0)];
 assert.equal(assessMarketMood(value,now).state,'MIXED');
});
test('old, future, failed and closed snapshots never create a current mood',()=>{
 for(const patch of [{usable:false},{cache_status:'STALE'},{is_market_open:false},{session_date:'2026-10-23'},{checked_at:'2026-10-26T04:59:14Z'},{checked_at:'2026-10-26T05:01:00Z'},{as_of:'2026-10-23T05:00:00Z'}]){
   assert.equal(assessMarketMood({...base(),...patch},now).state,'UNKNOWN');
 }
 assert.equal(assessMarketMood(null,now).state,'UNKNOWN');
});
test('shared live adapter keeps unavailable sector rows in the coverage denominator',()=>{
 const source=base();
 const indices=[source.nifty,quote('India VIX',1),...source.sectors.map(row=>({...row,category:'Sector'})),...Array.from({length:7},(_,i)=>({...quote(`Missing ${i}`,null,{status:'UNAVAILABLE'}),category:'Sector'}))];
 const adapted=liveMoodInput({...source,...source.breadth,breadth:undefined,indices});
 assert.equal(adapted.sectors.length,10);assert.equal(adapted.breadth.advances,60);
 assert.equal(assessMarketMood(adapted,now).state,'UNKNOWN');
 assert.equal(liveMoodInput(null),null);
 assert.equal(liveMoodInput({...source,...source.breadth,indices},true).usable,false);
 assert.equal(liveMoodInput({usable:false,cache_status:'WARMING',is_market_open:true}).breadth,null);
});
test('current but non-aligned sector timestamps cannot confirm Nifty',()=>{
 const live=base();live.sectors=live.sectors.map(row=>({...row,as_of:'2026-10-26T04:57:30Z'}));
 assert.equal(assessMarketMood(live,now).state,'UNKNOWN');
});
test('data eligibility is explicit and excludes insufficient or invalid counts',()=>{
 assert.equal(MARKET_MOOD_COVERAGE.minimumUniverseShare,.5);
 for(const breadth of [{advances:1,declines:0,unchanged:99,covered:100,universe:150},{advances:20,declines:10,unchanged:0,covered:30,universe:100},{advances:60,declines:30,unchanged:10,covered:99,universe:150}]){
   assert.equal(assessMarketMood({...base(),breadth},now).state,'UNKNOWN');
 }
});
test('no stale Nifty or delayed Nifty is substituted for a verified current quote',()=>{
 for(const nifty of [quote('Nifty 50',1,{status:'DELAYED_SNAPSHOT'}),quote('Nifty 50',1,{as_of:'2026-10-26T04:54:00Z'}),quote('Nifty 50',1,{health:{colour:'YELLOW',code:'DELAYED'}}),quote('Nifty 50',1,{change_pct:null})]){
   assert.equal(assessMarketMood({...base(),nifty},now).state,'UNKNOWN');
 }
});
test('sector identity is deduplicated and sparse valid rows do not pass coverage',()=>{
 const value=base();value.sectors=[quote('Nifty IT'),quote('Nifty IT'),quote('Nifty IT')];
 assert.equal(assessMarketMood(value,now).state,'UNKNOWN');
 value.sectors=[...base().sectors,...Array.from({length:7},(_,i)=>quote(`Missing ${i}`,1,{status:'UNAVAILABLE'}))];
 assert.equal(assessMarketMood(value,now).state,'UNKNOWN');
});
test('volatility remains separate from mood direction',()=>{
 const value={...base(),vix:quote('India VIX',12)};
 const result=assessMarketMood(value,now);assert.equal(result.state,'STRONG');assert.equal(result.volatility,'RISING');
 value.vix={...value.vix,change_pct:-8};assert.equal(assessMarketMood(value,now).state,'STRONG');
 assert.equal(assessMarketMood(value,now).volatility,'EASING');
});
test('IST session date is used around UTC midnight',()=>{
 const stamp=Date.parse('2026-10-25T23:30:00Z');assert.equal(indiaSessionDate(stamp),'2026-10-26');
 assert.equal(currentMoodQuote(quote('Nifty 50',1,{as_of:'2026-10-25T23:29:00Z'}),'2026-10-26',stamp),true);
});
test('plain brief has current leadership, no old flow report or ticker numbers',()=>{
 const live=base(),mood=assessMarketMood(live,now);
 const lines=buildLiveMarketBrief(mood,live,null,now),text=lines.join(' ');
 assert.equal(lines.length,2);assert.match(text,/IT and Pharma/);assert.match(text,/Auto trail Nifty/);
 assert.doesNotMatch(text,/FII|DII|20 completed|60 advancing|0.50%|AI confidence/);
});
test('unknown or expired mood is not replaced with old-session commentary',()=>{
 const live=base();const unknown=assessMarketMood({...live,is_market_open:false},now);
 assert.deepEqual(buildLiveMarketBrief(unknown,live,null,now),[]);
 const mood=assessMarketMood(live,now);
 assert.deepEqual(buildLiveMarketBrief(mood,live,null,now+180000),[]);
});
test('delayed global context is explicitly qualified and never changes Indian mood',()=>{
 const live=base(),mood=assessMarketMood(live,now);
 const markets={cache_status:'READY',futures:[quote('S&P 500 futures',1,{status:'DELAYED_SNAPSHOT',health:{colour:'YELLOW',code:'DELAYED'}}),quote('Nasdaq 100 futures',.5,{status:'DELAYED_SNAPSHOT',health:{colour:'YELLOW',code:'DELAYED'}})],commodities:[]};
 const lines=buildLiveMarketBrief(mood,live,markets,now);
 assert.equal(lines.length,3);assert.match(lines[2],/Delayed US futures are firmer/);assert.match(lines[2],/not live confirmation/);
 assert.equal(mood.state,'STRONG');
});
test('old global quotes and stale provider cache do not enter current brief',()=>{
 const live=base(),mood=assessMarketMood(live,now);
 const markets={cache_status:'READY',futures:[quote('S&P 500 futures',-1,{as_of:'2026-10-23T20:00:00Z'}),quote('Nasdaq 100 futures',-1,{as_of:'2026-10-23T20:00:00Z'})],commodities:[]};
 assert.equal(buildLiveMarketBrief(mood,live,markets,now).length,2);
 markets.cache_status='STALE';markets.futures=base().sectors;
 assert.equal(buildLiveMarketBrief(mood,live,markets,now).length,2);
});
test('oil context describes observed benchmarks without a guaranteed impact claim',()=>{
 const live=base(),mood=assessMarketMood(live,now);
 const markets={cache_status:'READY',futures:[],commodities:[quote('WTI futures',-1),quote('Brent futures',-2)]};
 const text=buildLiveMarketBrief(mood,live,markets,now).join(' ');
 assert.match(text,/both oil benchmarks are softer/);assert.doesNotMatch(text,/WTI|Brent|will|buy|sell/);
});
