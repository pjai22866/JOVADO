import test from 'node:test';
import assert from 'node:assert/strict';
import { HOURLY_SMA_CARDS, HOURLY_SMA_PERIODS, SMA_CARDS, SMA_GROUPS, SMA_PERIODS, cardForSettings, filterSortSmaRows } from '../src/lib/sma-cards.ts';

test('named cards use only approved periods, including all ordered crossover pairs', () => {
  assert.deepEqual([...SMA_PERIODS], [5,10,15,20,50,65,100,200]);
  assert.equal(new Set(SMA_CARDS.map(c => c.id)).size, SMA_CARDS.length);
  assert.equal(SMA_CARDS.length, 104);
  for (const group of SMA_GROUPS) {
    const cards = SMA_CARDS.filter(c => c.condition === group.id);
    assert.equal(cards.length, group.id.startsWith('ma_') ? 28 : 8);
    for (const card of cards) {
      assert.ok(SMA_PERIODS.includes(card.period));
      if (group.id.startsWith('ma_')) {
        assert.ok(card.longPeriod > card.period);
        assert.ok(SMA_PERIODS.includes(card.longPeriod));
      }
    }
  }
  assert.ok(SMA_CARDS.some(c => c.title === 'Price Cross Above 65 SMA'));
  assert.ok(SMA_CARDS.some(c => c.title === '20 SMA Cross Above 100 SMA'));
});

test('saved settings restore a price card or a clearly named two-average card', () => {
  const settings = {condition:'cross_above',period:65,long_period:100,proximity_pct:1,index_name:'Nifty IT'};
  assert.equal(cardForSettings(settings)?.title, 'Price Cross Above 65 SMA');
  assert.equal(cardForSettings({...settings,condition:'ma_cross_below'})?.title, '65 SMA Cross Below 100 SMA');
  assert.equal(cardForSettings({...settings,period:25}), undefined);
  assert.equal(cardForSettings({...settings,condition:'ma_cross_above',period:200,long_period:65}), undefined);
});

test('numeric ranking keeps missing values last in either direction and respects search/status', () => {
  const rows = [
    {symbol:'A',name:'Alpha',status:'MATCH',change_pct:2,close:100},
    {symbol:'B',name:'Beta',status:'MATCH',change_pct:10,close:90},
    {symbol:'C',name:'Gamma',status:'DATA_REQUIRED',change_pct:null,close:null},
  ];
  assert.deepEqual(filterSortSmaRows(rows,'','ALL','change_pct',true).map(r=>r.symbol),['B','A','C']);
  assert.deepEqual(filterSortSmaRows(rows,'','ALL','change_pct',false).map(r=>r.symbol),['A','B','C']);
  assert.deepEqual(filterSortSmaRows(rows,'alpha','MATCH','symbol',false).map(r=>r.symbol),['A']);
  assert.deepEqual(filterSortSmaRows(rows,'','DATA_REQUIRED','close',true).map(r=>r.symbol),['C']);
  assert.deepEqual(rows.map(r=>r.symbol),['A','B','C']);
});

test('hourly cards keep the approved periods and every ordered crossover pair', () => {
  assert.deepEqual([...HOURLY_SMA_PERIODS], [10,20,50,100,200]);
  assert.equal(HOURLY_SMA_CARDS.length, 50);
  for (const group of SMA_GROUPS) {
    const cards = HOURLY_SMA_CARDS.filter(card => card.condition === group.id);
    assert.equal(cards.length, group.id.startsWith('ma_') ? 10 : 5);
    assert.ok(cards.every(card => card.timeframe === '1H' && HOURLY_SMA_PERIODS.includes(card.period)));
  }
  const settings = {timeframe:'1H',condition:'ma_cross_above',period:50,long_period:200,proximity_pct:1,index_name:''};
  assert.equal(cardForSettings(settings)?.title, '50 SMA Cross Above 200 SMA');
  assert.equal(cardForSettings({...settings,period:65}), undefined);
});
