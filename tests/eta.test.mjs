import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const Eta = require('../lib/eta.js');
const Names = require('../lib/names.js');
const Snapshot = require('../lib/snapshot.js');

test('statusFor classifies empty-ETA remarks', () => {
  assert.deepEqual(Eta.statusFor({ etas: [], rmk: '未開頭班車' }),
    { kind: 'notStarted', label: '未開頭班', short: '未開頭班', title: '未開頭班車' });
  assert.equal(Eta.statusFor({ etas: [], rmk: '今日唔服務 · 平日 05:50–08:35' }).kind, 'todayOff');
  assert.equal(Eta.statusFor({ etas: [], rmk: '服務只限於星期六、日及公眾假期' }).kind, 'weekendOnly');
  assert.equal(Eta.statusFor({ etas: [], rmk: '服務只限於星期六、日及公眾假期' }).short, '假日先有');
  assert.equal(Eta.statusFor({ etas: [], rmk: '服務只限於平日' }).kind, 'weekdayOnly');
  assert.equal(Eta.statusFor({ etas: [], rmk: '已收車' }).kind, 'ended');
  assert.equal(Eta.statusFor({ etas: [], rmk: '' }).kind, 'none');
  assert.equal(Eta.statusFor({ etas: [], rmk: '' }).short, '—');
  assert.equal(Eta.statusFor({ etas: [{}], rmk: 'x' }).kind, 'eta');
  assert.equal(Eta.statusFor({ etas: [], rmk: '特別班次' }).short, '特別班次');
  assert.equal(Eta.statusFor({ etas: [], rmk: '今日／而家冇班次' }).short, '—');
});

test('groupKey folds variants and direction suffixes, keeps distinct names apart', () => {
  assert.equal(Names.groupKey('海栢花園'), Names.groupKey('海柏花園'));
  assert.equal(Names.groupKey('小西灣邨'), Names.groupKey('小西灣村'));
  assert.equal(Names.groupKey('屯門公路轉車站(屯門方向)'), Names.groupKey('屯門公路轉車站'));
  assert.notEqual(Names.groupKey('海柏花園'), Names.groupKey('海柏商場'));
  assert.equal(Names.groupKey(''), '');
});

test('createLoader dedupes concurrent calls, parses, caches fallback', async () => {
  let calls = 0;
  const ok = Snapshot.createLoader({
    url: './data/x.json',
    fetchFn: async () => { calls++; return { ok: true, json: async () => [1, 2] }; },
    parse: raw => raw.map(n => n * 10),
  });
  const [a, b] = await Promise.all([ok(), ok(), ok()]);
  assert.equal(calls, 1);
  assert.deepEqual(a, [10, 20]);
  assert.deepEqual(b, [10, 20]);

  let badCalls = 0;
  const bad = Snapshot.createLoader({
    url: './data/y.json',
    fetchFn: async () => { badCalls++; return { ok: false, status: 404 }; },
    fallback: () => ['fallback'],
  });
  assert.deepEqual(await bad(), ['fallback']);
  assert.deepEqual(await bad(), ['fallback']);
  assert.equal(badCalls, 1);
  bad.reset();
  await bad();
  assert.equal(badCalls, 2);
});
