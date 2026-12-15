/* 搜尋式語言：預設係普通包含搜尋；用 /…/ 包住就當正則（例如 /^9\d{2}$/、/旺角.*街/i）。
   瀏覽器用 classic script，`node --test` 用 CommonJS。 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Rxq = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const MAXLEN = 200;

  /** "abc" → 文字；"/旺角.*街/i" → 正則；壞正則回 {error}。 */
  function parse(term) {
    const raw = String(term == null ? '' : term).trim();
    const m = raw.match(/^\/([\s\S]*)\/([gimsuy]*)$/);
    if (!m) return { isRe: false, text: raw.toLowerCase(), raw };
    const src = m[1];
    const flags = m[2].replace(/[gy]/g, '');          // g/y 會令 test() 記住 lastIndex，唔要
    if (!src) return { isRe: true, src, flags, raw, error: '正則式唔可以空白' };
    if (src.length > MAXLEN) return { isRe: true, src, flags, raw, error: `正則式太長（最多 ${MAXLEN} 字）` };
    try {
      return { isRe: true, src, flags, raw, re: new RegExp(src, flags) };
    } catch (e) {
      return { isRe: true, src, flags, raw, error: (e && e.message) || '正則式有錯' };
    }
  }

  /** 切詞：空白／逗號分開，但 /…/ 入面嘅空白唔會切（/旺角 街/ 係一個詞）。 */
  function split(str) {
    const s = String(str == null ? '' : str);
    const out = [];
    let cur = '', inRe = false;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (inRe && c === '\\') { cur += c + (s[i + 1] || ''); i += 1; continue; }
      if (c === '/') { inRe = !inRe; cur += c; continue; }
      if (!inRe && /[\s,，、]/.test(c)) { if (cur) out.push(cur); cur = ''; continue; }
      cur += c;
    }
    if (cur) out.push(cur);
    return out;
  }

  function test(q, s) {
    const str = String(s == null ? '' : s);
    if (!q) return false;
    if (!q.isRe) return str.toLowerCase().includes(q.text);
    if (q.error || !q.re) return false;
    return q.re.test(str);
  }

  /** 路線號配對分數：0 完全一樣、1 開頭、2 包含、-1 唔中。 */
  function score(q, routeNumber) {
    const s = String(routeNumber == null ? '' : routeNumber);
    if (!q || !s) return -1;
    if (!q.isRe) {
      if (!q.text) return -1;
      const a = s.toLowerCase();
      if (a === q.text) return 0;
      if (a.startsWith(q.text)) return 1;
      if (a.includes(q.text)) return 2;
      return -1;
    }
    if (q.error || !q.re) return -1;
    const m = q.re.exec(s);
    if (!m) return -1;
    if (m.index === 0 && m[0].length === s.length) return 0;
    return m.index === 0 ? 1 : 2;
  }

  /** 「呢個詞有冇寫錯」——只對正則式有意思。 */
  function errorOf(q) { return q && q.isRe ? (q.error || '') : ''; }

  return { MAXLEN, parse, split, test, score, errorOf };
});
