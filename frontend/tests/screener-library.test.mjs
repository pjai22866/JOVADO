import test from 'node:test';
import assert from 'node:assert/strict';
import { groupUniverseIndices, filterScreenerRows, scannerFamily } from '../src/lib/screener-library.ts';
test('every index category is included, even unavailable quotes and new categories',()=>{
 const rows=[{index_name:'Nifty IT',category:'Sector',ok:false},{index_name:'Nifty 50',category:'Broad'},{index_name:'F&O Stocks',category:'F&O'},{index_name:'New index',category:'Future category'},{index_name:'Nifty IT',category:'Sector'}];
 const groups=groupUniverseIndices(rows);
 assert.equal(groups.flatMap(g=>g.indices).length,4);
 assert.ok(groups.some(g=>g.category==='Future category'));
});
test('index universe is a symbol intersection; absent members never fall back to all stocks',()=>{
 const rows=[{symbol:'TCS',status:'MATCH'},{symbol:'INFY',status:'DATA_REQUIRED'},{symbol:'ABC',status:'MATCH'}];
 assert.deepEqual(filterScreenerRows(rows,new Set(['TCS','INFY']),'','MATCH').map(r=>r.symbol),['TCS']);
 assert.deepEqual(filterScreenerRows(rows,new Set(),'','MATCH'),[]);
 assert.deepEqual(filterScreenerRows(rows,null,'inf','ALL').map(r=>r.symbol),['INFY']);
 assert.equal(filterScreenerRows(rows,null,'','ALL').length,3);
});
test('family labels describe catalogue conditions without changing their rules',()=>{
 assert.equal(scannerFamily({label:'Inside Bar',purpose:''}),'candles');
 assert.equal(scannerFamily({label:'20 EMA',purpose:''}),'averages');
 assert.equal(scannerFamily({label:'Volume Breakout',purpose:''}),'volume');
 assert.equal(scannerFamily({label:'VCP',purpose:''}),'price');
});
