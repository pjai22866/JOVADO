import {test} from 'node:test';
import assert from 'node:assert/strict';
import {feedHealth} from '../src/lib/home-health.ts';
import {homeChanges} from '../src/lib/home-changes.ts';
test('green quote expires locally without another server reply',()=>{
 const row={name:'test',price:10,status:'SNAPSHOT',as_of:'2026-10-27T06:00:00Z',health:{colour:'GREEN'}};
 assert.equal(feedHealth(row,false,Date.parse('2026-10-27T06:06:00Z')).colour,'YELLOW');
 assert.equal(feedHealth(row,false,Date.parse('2026-10-27T06:01:00Z')).colour,'GREEN');
});
test('sector crossover comparison rejects stale and previous-session observations',()=>{
 const a={usable:true,session_date:'2026-10-27',checked_at:'2026-10-27T06:00:00Z',sectors:{all:[{index_name:'IT',relative_move_pct:-0.2}]}};
 const b={...a,checked_at:'2026-10-27T06:00:15Z',sectors:{all:[{index_name:'IT',relative_move_pct:0.2}]}};
 assert.equal(homeChanges(a,b).length,1);
 assert.deepEqual(homeChanges(a,{...b,checked_at:'2026-10-27T06:05:00Z'}),[]);
 assert.deepEqual(homeChanges(a,{...b,session_date:'2026-10-28'}),[]);
});

import {assessClosingMood,assessMarketMood} from '../src/lib/home-mood.ts';
import {usableHomeLive} from '../src/lib/home-live.ts';
test('closing mood is dated and cannot satisfy live eligibility',()=>{
 const index=(name,change,category='Sector',previous='2026-10-26')=>({name,price:100,change_pct:change,category,status:'EOD',as_of:'2026-10-27',previous_session:previous});
 const closing={mode:'CLOSING',usable:true,is_market_open:false,cache_status:'READY',session_date:'2026-10-27',as_of:'2026-10-27',previous_session:'2026-10-26',advances:70,declines:20,unchanged:10,covered:100,universe:100,indices:[index('Nifty 50',1,'Broad'),index('IT',2),index('Bank',1),index('Auto',3)]};
 assert.equal(assessClosingMood(closing).state,'STRONG');
 assert.equal(usableHomeLive(closing),false);
 assert.equal(assessMarketMood({...closing,breadth:closing}).state,'UNKNOWN');
 assert.equal(assessClosingMood({...closing,indices:closing.indices.map(r=>({...r,previous_session:'2026-10-23'}))}).state,'UNKNOWN');
});
test('a closed India session does not alter an independently fresh external quote',()=>{
 const now=Date.parse('2026-10-27T16:00:00Z');
 const global={name:'US futures',price:100,change_pct:1,status:'SNAPSHOT',as_of:'2026-10-27T15:59:00Z',health:{colour:'GREEN',code:'UPDATED'}};
 assert.equal(feedHealth(global,false,now).colour,'GREEN');
});
