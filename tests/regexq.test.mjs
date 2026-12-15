import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const Rxq = require('../lib/regexq.js');

test('plain text is not a regex', () => {
  const q = Rxq.parse('旺角');
  assert.equal(q.isRe, false);
  assert.equal(q.text, '旺角');
  assert.ok(Rxq.test(q, '旺角站'));
  assert.ok(!Rxq.test(q, '尖沙咀'));
});

test('/…/ becomes a regex and ignores case with i', () => {
  const q = Rxq.parse('/^9\\d{2}$/');
  assert.equal(q.isRe, true);
  assert.equal(q.error, undefined);
  assert.ok(Rxq.test(q, '960'));
  assert.ok(!Rxq.test(q, '96'));
  const ci = Rxq.parse('/abc/i');
  assert.ok(Rxq.test(ci, 'ABCD'));
});

test('bad regex reports an error instead of throwing', () => {
  const q = Rxq.parse('/[unclosed/');
  assert.equal(q.isRe, true);
  assert.ok(q.error);
  assert.equal(Rxq.test(q, 'anything'), false);
  assert.equal(Rxq.score(q, '12'), -1);
});

test('g/y flags are stripped so test() stays stateless', () => {
  const q = Rxq.parse('/a/g');
  assert.equal(q.flags, '');
  assert.ok(Rxq.test(q, 'a'));
  assert.ok(Rxq.test(q, 'a'));       // 唔會因為 lastIndex 而第二次 fail
  assert.ok(!Rxq.test(q, 'b'));
});

test('empty pattern is flagged', () => {
  assert.ok(Rxq.parse('//').error);
});

test('too long pattern is refused', () => {
  const q = Rxq.parse('/' + 'a'.repeat(Rxq.MAXLEN + 1) + '/');
  assert.ok(q.error);
});

test('split keeps spaces inside /…/ together', () => {
  assert.deepEqual(Rxq.split('屯門 美孚'), ['屯門', '美孚']);
  assert.deepEqual(Rxq.split('/旺角 街/ 美孚'), ['/旺角 街/', '美孚']);
  assert.deepEqual(Rxq.split('長沙灣,樂富'), ['長沙灣', '樂富']);
  assert.deepEqual(Rxq.split('a，b、c'), ['a', 'b', 'c']);
  assert.deepEqual(Rxq.split('/a\\/b/ c'), ['/a\\/b/', 'c']);   // 轉義斜線唔會斷
});

test('literal route scoring is unchanged', () => {
  const q = Rxq.parse('12');
  assert.equal(Rxq.score(q, '12'), 0);
  assert.equal(Rxq.score(q, '12A'), 1);
  assert.equal(Rxq.score(q, 'N12'), 2);
  assert.equal(Rxq.score(q, '96'), -1);
});

test('regex route scoring ranks full match first', () => {
  const exact = Rxq.parse('/^12[a-c]$/i');
  assert.equal(Rxq.score(exact, '12A'), 0);
  assert.equal(Rxq.score(exact, 'N12A'), -1);          // 有 ^…$ 就唔會中途命中
  const loose = Rxq.parse('/12[a-c]/i');
  assert.equal(Rxq.score(loose, 'N12A'), 2);
  assert.equal(Rxq.score(loose, '12D'), -1);
});
