import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const F = require('../lib/fuel.js');
const DB = JSON.parse(readFileSync(new URL('../data/fuel.json', import.meta.url)));

const MAONSHAN = { lat: 22.4246, lon: 114.2316 };

test('data/fuel.json is a well-formed snapshot (消委會油價資訊通)', () => {
  assert.ok(Array.isArray(DB), 'top level must be an array');
  assert.ok(DB.length >= 150, `expected >=150 stations, got ${DB.length}`);
  for (const r of DB) {
    assert.ok(Array.isArray(r), 'row is an array');
    assert.equal(r.length, 8, 'row = [name, addr, lat, lon, co, fuels, hours, tel]');
    const [name, addr, lat, lon, co, fuels, hours, tel] = r;
    assert.ok(typeof name === 'string' && name.trim().length > 0, 'name');
    assert.ok(typeof addr === 'string' && addr.trim().length > 0, 'addr');
    assert.ok(lat > 22.1 && lat < 22.6, `lat out of HK: ${lat}`);
    assert.ok(lon > 113.8 && lon < 114.5, `lon out of HK: ${lon}`);
    assert.ok(['中石化', '中國石油', '加德士', '埃索', '蜆殼'].includes(co), `company: ${co}`);
    assert.match(fuels, /^[gdl]+$/, `fuels: ${fuels}`);
    assert.ok(typeof hours === 'string', 'hours');
    assert.match(tel, /^\d{4} \d{4}$/, `tel: ${tel}`);
  }
  const keys = DB.map(r => r[0] + '|' + r[1]);
  assert.equal(new Set(keys).size, DB.length, 'name+addr must be unique');
  const petrol = DB.filter(r => r[5].includes('g')).length;
  const lpg = DB.filter(r => r[5].includes('l')).length;
  assert.ok(petrol >= 150 && petrol < DB.length, `petrol stations: ${petrol}`);
  assert.ok(lpg >= 60, `LPG stations: ${lpg}`);
  assert.ok(DB.every(r => r[5].length >= 1), 'every station sells at least one fuel');
});

test('parse drops broken rows and normalises fuels to single letters', () => {
  const rows = F.parse([
    ['馬鞍山站', '新界馬鞍山鞍山里21號', 22.41879, 114.23258, '蜆殼', 'dgl', '24小時', '2631 1234'],
    ['', '冇名', 22.4, 114.2, '中石化', 'dg', '', '2631 0000'],
    ['冇座標', 'x', null, 114.2, '中石化', 'dg', '', ''],
    ['冇燃油', 'y', 22.4, 114.2, '埃索', '', '', '2631 2222'],
  ]);
  assert.equal(rows.length, 2);
  assert.deepEqual(rows[0], {
    name: '馬鞍山站', addr: '新界馬鞍山鞍山里21號', lat: 22.41879, lon: 114.23258,
    co: '蜆殼', fuels: ['d', 'g', 'l'], hours: '24小時', tel: '2631 1234',
  });
  assert.deepEqual(rows[1].fuels, []);
  assert.equal(rows[1].hours, '');
});

test('rank sorts by metres, dedupes name+addr, tolerates no origin', () => {
  const rows = F.parse([
    ['B站', '龍運街', 22.43, 114.2316, '蜆殼', 'dg', '', '1111 2222'],
    ['A站', '鞍山里', 22.4247, 114.2316, '中石化', 'dg', '', '1111 3333'],
    ['A站', '鞍山里', 22.4247, 114.2316, '中石化', 'dg', '', '1111 3333'],
  ]);
  const out = F.rank(rows, MAONSHAN);
  assert.equal(out.length, 2);
  assert.equal(out[0].name, 'A站');
  assert.ok(out[0].m < 50, 'nearest ~11 m, got ' + out[0].m);
  assert.equal(F.rank(rows, null)[0].m, null);
});

test('filter keeps only rows that sell the selected fuel', () => {
  const rows = F.parse([
    ['油站', 'A', 22.4, 114.2, '蜆殼', 'dg', '', '1111 2222'],
    ['氣站', 'B', 22.4, 114.2, '埃索', 'l', '', '1111 3333'],
    ['油氣站', 'C', 22.4, 114.2, '加德士', 'dgl', '', '1111 4444'],
  ]);
  assert.equal(F.filter(rows, 'all').length, 3);
  assert.deepEqual(F.filter(rows, 'g').map(r => r.name), ['油站', '油氣站']);
  assert.deepEqual(F.filter(rows, 'l').map(r => r.name), ['氣站', '油氣站']);
  assert.deepEqual(F.filter(rows, 'd').map(r => r.name), ['油站', '油氣站']);
  assert.equal(F.filter(rows, '').length, 3);
});

test('fuelLabels maps letters to zh labels in 汽油/柴油/石油氣 order, skips unknown', () => {
  assert.deepEqual(F.fuelLabels(['d', 'g', 'l']), ['汽油', '柴油', '石油氣']);
  assert.deepEqual(F.fuelLabels(['g', 'x']), ['汽油']);
  assert.deepEqual(F.fuelLabels(null), []);
});

test('fmtDist switches to km at 1000 m', () => {
  assert.equal(F.fmtDist(654), '654 米');
  assert.equal(F.fmtDist(1234), '1.2 公里');
  assert.equal(F.fmtDist(NaN), '');
});
