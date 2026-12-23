import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const read = f => fs.readFileSync(new URL('../' + f, import.meta.url), 'utf8');

test('version strings stay in sync (BUILD / meta / ?v= / SW caches)', () => {
  const app = read('app.js'), html = read('index.html'), sw = read('sw.js');
  const build = app.match(/BUILD = '(v\d+)'/)?.[1];
  assert.ok(build, 'BUILD in app.js');
  assert.equal(html.match(/<meta name="app-build" content="(v\d+)">/)?.[1], build);
  assert.equal(sw.match(/buseta-shell-(v\d+)/)?.[1], build);
  assert.equal(sw.match(/buseta-runtime-(v\d+)/)?.[1], build);
  const vs = [...html.matchAll(/\?v=(v?\d+)/g)].map(m => m[1]);
  assert.ok(vs.length >= 10, 'versioned assets present');
  assert.ok(vs.every(v => v === build.slice(1)), `all ?v= == ${build}: ${vs.join(',')}`);
});
