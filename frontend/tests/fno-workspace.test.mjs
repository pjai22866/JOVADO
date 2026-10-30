import { test } from 'node:test';
import assert from 'node:assert/strict';
import { defaultWorkspaceFilters, filterFutures, researchFnoHref } from '../src/lib/fno-workspace.ts';

const rows = [
  { symbol: 'AAA', expiry: '2026-11-24', group: 'LONG_BUILDUP', price_change_pct: 1, oi_change_pct: 5, rollover_window: true, priority: {level:'WATCH',sort_order:2} },
  { symbol: 'BBB', expiry: '2026-12-29', group: 'SHORT_BUILDUP', price_change_pct: -2, oi_change_pct: 10, rollover_window: false, priority: {level:'REVIEW_FIRST',sort_order:1} },
  { symbol: 'AAC', expiry: '2026-11-24', group: 'LONG_BUILDUP', price_change_pct: null, oi_change_pct: null, rollover_window: false },
];
test('position, search, expiry, priority and rollover filters combine without reclassifying source rows', () => {
  const filters = {...defaultWorkspaceFilters, group:'LONG_BUILDUP',search:' aa ',expiry:'2026-11-24',priority:'WATCH',rollover:true};
  assert.deepEqual(filterFutures(rows,filters).map(row=>row.symbol),['AAA']);
  assert.deepEqual(filterFutures(rows,{...filters,expiry:'2026-12-29'}),[]);
  assert.deepEqual(filterFutures(rows,{...defaultWorkspaceFilters,priority:'UNAVAILABLE'}).map(row=>row.symbol),['AAC']);
  assert.equal(filterFutures(rows,defaultWorkspaceFilters).length,3);
});
test('numeric sorting preserves genuine negative values and keeps missing values last without mutating snapshots', () => {
  assert.deepEqual(filterFutures(rows,{...defaultWorkspaceFilters,sort:'price'}).map(row=>row.symbol),['AAA','BBB','AAC']);
  assert.deepEqual(filterFutures(rows,{...defaultWorkspaceFilters,sort:'oi'}).map(row=>row.symbol),['BBB','AAA','AAC']);
  assert.deepEqual(filterFutures(rows,{...defaultWorkspaceFilters,sort:'priority'}).map(row=>row.symbol),['BBB','AAA','AAC']);
  assert.deepEqual(rows.map(row=>row.symbol),['AAA','BBB','AAC']);
});
test('stock research navigation encodes symbols and selects the existing F&O tab', () => {
  assert.equal(researchFnoHref('M&M'),'/research/stock-profile/M%26M?tab=F%26O%20data');
});
