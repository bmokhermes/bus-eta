import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const Place = require('../lib/place.js');

const RAW = {
  defR: 450,
  places: [
    { n: '尖沙咀', c: [22.2976, 114.1731], geo: true, kw: ['尖東'], s: 2, in: 3 },
    { n: '樂富', c: [22.3384, 114.1874], geo: true, kw: ['橫頭磡'], s: 1, in: 2 },
    { n: '屯門', c: [22.4, 113.97], geo: false, kw: [], s: 1, in: 1 },
  ],
};

// 索引 0..4
const NAMES = [
  '尖沙咀警署, 彌敦道',   // 0  TST
  '尖東站 k11 musea',     // 1  TST（站名唔含「尖沙咀」）
  '樂富廣場',             // 2  樂富
  '橫頭磡邨宏業樓',       // 3  樂富（站名唔含「樂富」）
  '屯門公路轉車站',       // 4  屯門（遠）
];
const PTS = [
  [22.2976, 114.1725],
  [22.2950, 114.1755],
  [22.3384, 114.1870],
  [22.3392, 114.1856],
  [22.3510, 114.0300],
];
const opt = (extra) => Object.assign({ names: NAMES, pts: PTS }, extra || {});
const idx = Place.build(RAW);

test('build() indexes names and alias keywords', () => {
  assert.equal(idx.byName.get('尖沙咀').n, '尖沙咀');
  assert.equal(idx.byKw.get('橫頭磡').n, '樂富');
  assert.equal(Place.lookup(idx, '尖東').n, '尖沙咀', '打別名都識認返個地名');
  assert.equal(Place.lookup(idx, '不存在'), null);
});

test('resolve() keeps the plain name matches in strict', () => {
  const r = Place.resolve(idx, '尖沙咀', opt());
  assert.deepEqual([...r.strict], [0]);
  assert.ok(r.set.has(0));
});

test('geo expansion pulls in nearby stops whose name differs (260X case)', () => {
  const r = Place.resolve(idx, '尖沙咀', opt());
  assert.ok(r.geo.has(1), '尖東站 K11 MUSEA 喺 450 米內 → 要包');
  assert.ok(r.set.has(1));
});

test('alias keyword adds stops even outside the radius (樂富 → 橫頭磡)', () => {
  const r = Place.resolve(idx, '樂富', opt({ radius: 100 }));   // 半徑細到唔會靠距離命中
  assert.deepEqual([...r.strict], [2]);
  assert.ok(r.geo.has(3), 'kw 命中嘅站要加，唔受半徑限制');
});

test('radius option is respected', () => {
  const bare = Place.build({ places: [{ n: '尖沙咀', c: [22.2976, 114.1731], geo: true, kw: [], s: 1 }] });
  const near = Place.resolve(bare, '尖沙咀', opt({ radius: 100 }));
  const far = Place.resolve(bare, '尖沙咀', opt({ radius: 600 }));
  assert.equal(near.geo.has(1), false, '100 米唔夠遠，唔應該包');
  assert.equal(far.geo.has(1), true);
});

test('geo:false places never expand by distance (屯門 etc.)', () => {
  const r = Place.resolve(idx, '屯門', opt({ radius: 5000 }));
  assert.deepEqual([...r.set], [4], '屯門只出站名命中，唔會拉埋方圓 5 km 嘅站');
});

test('on:false disables expansion (「只搜站名」開關)', () => {
  const r = Place.resolve(idx, '尖沙咀', opt({ on: false }));
  assert.deepEqual([...r.set], [0]);
  assert.equal(r.place.n, '尖沙咀', '但仍然知道係地名（UI 可以顯示）');
});

test('unknown term → empty sets, no crash', () => {
  const r = Place.resolve(idx, 'zzz', opt());
  assert.equal(r.set.size, 0);
  assert.equal(r.place, null);
  const noIdx = Place.resolve(null, '尖沙咀', opt());
  assert.equal(noIdx.place, null, '冇 place 索引都唔會爆');
  assert.equal(noIdx.set.size, 1, '仍然可以用站名直接命中');
});

test('label() describes the expansion for the UI chip', () => {
  const r = Place.resolve(idx, '尖沙咀', opt({ radius: 450 }));
  assert.match(Place.label(r), /尖沙咀：連方圓 450 米內 2 個站/);
  const off = Place.resolve(idx, '屯門', opt());
  assert.match(Place.label(off), /站名內 1 個站/);
});
