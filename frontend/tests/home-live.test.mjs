import {test} from 'node:test';
import assert from 'node:assert/strict';
import {usableHomeLive} from '../src/lib/home-live.ts';

const now=Date.parse('2026-10-27T05:00:00Z');
const live=()=>({usable:true,is_market_open:true,session_date:'2026-10-27',cache_status:'READY',checked_at:'2026-10-27T04:59:45Z'});

test('current panels expire even when a retained response still says READY',()=>{
  assert.equal(usableHomeLive(live(),false,now),true);
  assert.equal(usableHomeLive(live(),false,now+31000),false);
});
test('closed, failed, future and previous-session responses cannot become current Home data',()=>{
  for (const patch of [{is_market_open:false},{session_date:'2026-10-26'},{checked_at:'2026-10-27T05:00:01Z'},{usable:false},{cache_status:'STALE'},{checked_at:null}]) {
    assert.equal(usableHomeLive({...live(),...patch},false,now),false);
  }
  assert.equal(usableHomeLive(live(),true,now),false);
  assert.equal(usableHomeLive(null,false,now),false);
});
