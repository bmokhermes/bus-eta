import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const Nlb = require('../lib/nlb.js');

test('splitName handles the NLB "A > B" form', () => {
  assert.deepEqual(Nlb.splitName('梅窩碼頭 > 大澳'), { o: '梅窩碼頭', d: '大澳' });
  assert.deepEqual(Nlb.splitName('梅窩碼頭  >  昂坪'), { o: '梅窩碼頭', d: '昂坪' });
  assert.deepEqual(Nlb.splitName('東涌站巴士總站 > 梅窩碼頭'), { o: '東涌站巴士總站', d: '梅窩碼頭' });
});

test('splitName survives a single-ended name', () => {
  assert.deepEqual(Nlb.splitName('大澳'), { o: '大澳', d: '' });
  assert.deepEqual(Nlb.splitName(''), { o: '', d: '' });
});

test('hkToIso pins the +08:00 offset (device clock may be UTC)', () => {
  assert.equal(Nlb.hkToIso('2026-12-15 20:10:00'), '2026-12-15T20:10:00+08:00');
  assert.equal(Nlb.hkToIso('2026-12-15 20:10'), '2026-12-15T20:10:00+08:00');
  assert.equal(Nlb.hkToIso('nonsense'), null);
});

test('norm drops rows without a time and keeps the variant label', () => {
  const j = { estimatedArrivals: [
    { estimatedArrivalTime: '2026-12-15 20:10:00', routeVariantName: 'Via: Mui Wo Old Town', noGPS: 0 },
    { estimatedArrivalTime: '', routeVariantName: '' },
    { estimatedArrivalTime: '2026-12-15 21:00:00', routeVariantName: '', noGPS: 1 },
  ] };
  const r = Nlb.norm(j);
  assert.equal(r.length, 2);
  assert.equal(r[0].variant, 'Via: Mui Wo Old Town');
  assert.equal(r[0].eta, '2026-12-15T20:10:00+08:00');
  assert.equal(r[1].noGPS, true);
});

test('norm is empty-safe for the {} the API returns off-service', () => {
  assert.deepEqual(Nlb.norm({}), []);
  assert.deepEqual(Nlb.norm(null), []);
});
