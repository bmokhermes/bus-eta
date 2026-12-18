import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import fs from 'node:fs';

const require = createRequire(import.meta.url);
const Sched = require('../lib/schedule.js');

const FIXTURE = {
  v: 1,
  upd: '2026-12-08',
  r: {
    'K|87D': { nv: 3, var: ['不經馬鞍山市中心'], wk: [330, 1458, 7], sa: [330, 1458, 5], su: [330, 1455, 7] },
    'K|10': { nv: 1, cir: 1, wk: [360, 1445, 12] },
    'C|962X': { nv: 1, wk: [510, 1451, 7], sa: [510, 1451, 10], su: [350, 1451, 10] },
    'C|962': { nv: 1, wk: [350, 515, 9], sa: [350, 510, 12], sp: [{ n: '經掃管笏', b: 'I', wk: [1110, 1150, 20] }] },
  },
};

const map = Sched.parse(FIXTURE);

test('parse() indexes by operator|route and keeps the update date', () => {
  assert.equal(map.upd, '2026-12-08');
  assert.equal(map.size, 4);
  assert.ok(map.has('K|87D'));
});

test('lookup() is case-insensitive and accepts the index row', () => {
  assert.ok(Sched.lookup(map, 'K', '87d'));
  assert.ok(Sched.lookup(map, 'C', '962x'));
  assert.equal(Sched.lookup(map, 'K', '999'), null);
  assert.equal(Sched.lookup(map, 'K', ''), null);
});

test('dayType() decides 平日 / 星期六 / 星期日 in HK time, not device time', () => {
  // 2026-12-09 09:00 HKT = Wed → 平日
  assert.equal(Sched.dayType(Date.parse('2026-12-09T09:00:00+08:00')), 'wk');
  assert.equal(Sched.dayType(Date.parse('2026-12-12T09:00:00+08:00')), 'sa');
  assert.equal(Sched.dayType(Date.parse('2026-12-13T09:00:00+08:00')), 'su');
  // 2026-12-12 01:00 HKT is still Saturday even though UTC is Friday evening
  assert.equal(Sched.dayType(Date.parse('2026-12-12T01:00:00+08:00')), 'sa');
});

test('fmtHM() wraps past-midnight times', () => {
  assert.equal(Sched.fmtHM(330), '05:30');
  assert.equal(Sched.fmtHM(1458), '00:18');
  assert.equal(Sched.fmtHM(1440), '00:00');
  assert.equal(Sched.fmtHM(null), '');
});

test('label() renders 平日 05:30–00:18 · 約 7 分鐘', () => {
  assert.equal(Sched.label(map.get('K|87D'), 'wk'), '平日 05:30–00:18 · 約 7 分鐘');
  assert.equal(Sched.label(map.get('K|87D'), 'sa'), '星期六 05:30–00:18 · 約 5 分鐘');
  assert.equal(Sched.label(map.get('C|962X'), 'su'), '星期日 05:50–00:11 · 約 10 分鐘');
  // route that does not run that day type
  assert.equal(Sched.label(map.get('K|10'), 'sa'), '');
  assert.equal(Sched.label(null, 'wk'), '');
});

test('label() handles long headways and missing headway', () => {
  assert.equal(Sched.label({ wk: [360, 1380, 60] }, 'wk'), '平日 06:00–23:00 · 約 1 小時');
  assert.equal(Sched.label({ wk: [360, 1380, null] }, 'wk'), '平日 06:00–23:00');
});

test('spread() exposes the headway range for a tooltip', () => {
  assert.equal(Sched.spread({ wk: [330, 1458, 8, 4, 12] }, 'wk'), '4–12 分鐘');
  assert.equal(Sched.spread({ wk: [330, 1458, 8] }, 'wk'), '');
  assert.equal(Sched.spread(null, 'wk'), '');
});

test('tags() reports 循環線 and variant count', () => {
  assert.deepEqual(Sched.tags(map.get('K|10')), ['循環線', '只限平日']);   // fixture 只有平日
  assert.deepEqual(Sched.tags(map.get('K|87D')), []);              // 多走線唔等於特別班次（v205）
  assert.deepEqual(Sched.tags(map.get('C|962')), ['早上繁忙時間', '含特別班次']);   // 有 sp（經掃管笏，平日 3 班）
  assert.deepEqual(Sched.tags(map.get('C|962X')), []);
  assert.deepEqual(Sched.tags(null), []);
});

test('tags(entry, day) flags peak windows, weekday-only and 今日唔服務', () => {
  // 962：去程 平日 05:50–08:35（早上繁忙）、星期六有、星期日冇
  const e = { nv: 1, wk: [350, 515, 9], sa: [350, 510, 12] };
  assert.deepEqual(Sched.tags(e, 'wk'), ['早上繁忙時間']);
  assert.deepEqual(Sched.tags(e, 'su'), ['今日唔服務']);
  // 有 sp（特別班次走線）才標 特別班次
  const e2 = { nv: 1, wk: [350, 515, 9], sa: [350, 510, 12], sp: [{ n: '經掃管笏', b: 'I', wk: [1110, 1150, 20] }] };
  assert.deepEqual(Sched.tags(e2, 'wk'), ['早上繁忙時間', '含特別班次']);
  // 只限平日（星期六日都冇）
  assert.deepEqual(Sched.tags({ wk: [360, 1200, 10] }, 'wk'), ['只限平日']);
  // 黃昏才開
  assert.deepEqual(Sched.tags({ wk: [1110, 1150, 20], sa: [1110, 1150, 20], su: [1110, 1150, 20] }, 'wk'), ['傍晚繁忙時間']);
  assert.deepEqual(Sched.tags(null, 'wk'), []);
});

test('forDir() picks the variant matching the travel direction', () => {
  const e = { nv: 2, d: [
    { n: '屯門(龍門居) - 銅鑼灣(摩頓台)', wk: [350, 515, 9] },
    { n: '銅鑼灣(摩頓台) - 屯門(龍門居)(經掃管笏)', wk: [1110, 1150, 20] },
  ] };
  const out = Sched.forDir(e, '屯門(龍門居)', '銅鑼灣(摩頓台)');
  assert.equal(out.wk[0], 350);
  const back = Sched.forDir(e, '銅鑼灣(摩頓台)', '屯門(龍門居)');
  assert.equal(back.wk[0], 1110);
  assert.equal(Sched.forDir(e, '唔存在', '乜嘢'), null);
  assert.equal(Sched.forDir({ wk: [1, 2] }, 'a', 'b'), null);
});

test('label() renders a second service window (962 回程 06:00–08:35、18:30–19:10)', () => {
  const e = { wk: [360, 515, 20, 20, 25, 1110, 1150] };
  assert.equal(Sched.label(e, 'wk'), '平日 06:00–08:35、18:30–19:10 · 約 20 分鐘');
  assert.deepEqual(Sched.tags(e, 'wk'), ['傍晚繁忙時間', '只限平日']);   // fixture 只有平日
});

test('forDir() prefers the b field (coordinate-assigned direction) over names', () => {
  const e = { nv: 1, d: [{ b: 'I', wk: [450, 540, 8] }, { b: 'O', wk: [1060, 1110, 15] }] };
  assert.equal(Sched.forDir(e, '隨便', '乜都', 'I').wk[0], 450);
  assert.equal(Sched.forDir(e, '隨便', '乜都', 'O').wk[0], 1060);
  assert.equal(Sched.forDir(e, 'x', 'y', 'X'), null);
});

test('real snapshot is complete and sane', () => {
  const raw = JSON.parse(fs.readFileSync(new URL('../data/schedules.json', import.meta.url), 'utf8'));
  const m = Sched.parse(raw);
  assert.ok(m.size > 900, 'expected >900 routes, got ' + m.size);
  assert.match(m.upd, /^\d{4}/);
  for (const [k, e] of m) {
    const days = ['wk', 'sa', 'su'].filter(d => e[d]);
    const tlDays = ['wk', 'sa', 'su'].filter(d => e.tl && e.tl[d] && e.tl[d].length);
    assert.ok(days.length + tlDays.length, k + ' has no day data');
    for (const d of days) {
      const [first, last, hd] = e[d];
      assert.ok(first >= 0 && first <= 1800, `${k} ${d} first=${first}`);   // 03:00 next day is still 1620
      assert.ok(last >= 0 && last <= 1800, `${k} ${d} last=${last}`);
      assert.ok(last >= first - 60, `${k} ${d} last<first`);
      if (hd != null) assert.ok(hd >= 1 && hd <= 120, `${k} ${d} headway=${hd}`);
    }
  }
  const d = m.get('K|87D');
  assert.ok(d && d.wk, '87D should have weekday service');
  assert.ok(Sched.label(d, 'wk').startsWith('平日 05:'));
  // 稀疏班次（tl）：NA20 一日兩班（00:25、04:30）唔會再消失
  const na = m.get('C|NA20');
  assert.ok(na && na.tl && na.tl.wk.join(',') === '25,270', 'NA20 sparse times');
  assert.equal(Sched.label({ tl: { wk: [25, 270] } }, 'wk'), '平日 00:25、04:30');
  assert.ok(Sched.runsDay(na, 'wk'));
});
