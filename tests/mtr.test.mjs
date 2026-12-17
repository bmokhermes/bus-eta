import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// data/mtr.json 由 scripts/fetch_mtr.py 產生（hkbus routeFareList lrtfeeder）
const db = JSON.parse(readFileSync(new URL('../data/mtr.json', import.meta.url), 'utf8'));

test('mtr data: routes are unique, stop refs valid, coords present', () => {
  assert.ok(db.routes.length >= 40, 'expect >= 40 route entries');
  assert.ok(db.stops.length >= 500, 'expect >= 500 stops');
  const keys = new Set();
  for (const r of db.routes) {
    assert.ok(!keys.has(r.k), 'duplicate route key ' + r.k);
    keys.add(r.k);
    assert.ok(r.k.startsWith('M:'), 'route key prefix');
    assert.ok(r.b === 'O' || r.b === 'I');
    assert.ok(r.p.length >= 2);
    for (const i of r.p) assert.ok(i >= 0 && i < db.stops.length, 'bad stop index');
  }
  const ids = new Set();
  for (const s of db.stops) {
    assert.ok(typeof s[0] === 'string' && s[0], 'stop id');
    assert.ok(!ids.has(s[0]), 'duplicate stop id ' + s[0]);
    ids.add(s[0]);
    assert.ok(typeof s[3] === 'number' && s[3] > 22 && s[3] < 22.6, 'lat in HK ' + s[3]);
    assert.ok(typeof s[4] === 'number' && s[4] > 113.8 && s[4] < 114.5, 'lng in HK ' + s[4]);
  }
});

test('mtr data: K53 is present with both directions', () => {
  const k53 = db.routes.filter(r => r.r === 'K53');
  assert.ok(k53.length >= 2);
  assert.ok(k53.some(r => r.b === 'O' && r.o.includes('屯門')));
});
