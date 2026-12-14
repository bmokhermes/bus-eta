/* 地名層：把「用戶打嘅地名」展開成「一堆站」。
   原因：站名 ≠ 地名（260X 屯門→紅磡嘅尖沙咀落車站叫「廣東道,新港中心」；2B/2F 停
   「橫頭磡邨」而唔係「樂富」）。只做站名 substring 就一定配唔到。
   資料由 scripts/build_places.py 產生（data/places.json）。
   Classic script for the browser, CommonJS for `node --test`. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Place = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const R_EARTH = 6371000;

  function hav(a1, o1, a2, o2) {
    const toR = Math.PI / 180;
    const la1 = a1 * toR, lo1 = o1 * toR, la2 = a2 * toR, lo2 = o2 * toR;
    const h = Math.sin((la2 - la1) / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin((lo2 - lo1) / 2) ** 2;
    return 2 * R_EARTH * Math.asin(Math.sqrt(h));
  }

  /** raw = data/places.json → { defR, list, byName:Map(name→place), byKw:Map(kw→place) }. */
  function build(raw) {
    const src = (raw && raw.places) || [];
    const list = [], byName = new Map(), byKw = new Map();
    for (const p of src) {
      if (!p || !p.n) continue;
      const pl = { n: p.n, c: p.c || null, geo: p.geo !== false, kw: p.kw || [], s: p.s || 0, in: p.in || 0 };
      list.push(pl);
      byName.set(pl.n, pl);
      for (const k of pl.kw) if (!byKw.has(k)) byKw.set(k, pl);
    }
    return { defR: Number((raw && raw.defR) || 450), list, byName, byKw };
  }

  /** 打「尖東」都應該當係「尖沙咀」嗰個地名（kw 反向查）。 */
  function lookup(idx, term) {
    if (!idx || !term) return null;
    return idx.byName.get(term) || idx.byKw.get(term) || null;
  }

  /**
   * 把一個搜尋詞展開成站集合。
   * opts = { names: [lowercased name...], pts: [[lat,lon]...], radius: m, on: boolean }
   * 回傳 { place, r, strict:Set, geo:Set, set:Set }；set = strict ∪ geo。
   * geo 只在地名存在、geo=true、且有座標時才計。
   */
  function resolve(idx, term, opts) {
    const o = opts || {};
    const names = o.names || [];
    const pts = o.pts || [];
    const t = String(term || '').toLowerCase();
    const strict = new Set();
    if (t) for (let i = 0; i < names.length; i++) if (names[i].includes(t)) strict.add(i);

    const pl = lookup(idx, term);
    const geo = new Set();
    const r = Number(o.radius) || (idx ? idx.defR : 450);
    if (pl && pl.geo && o.on !== false && pl.c) {
      const [la, lo] = pl.c;
      for (let i = 0; i < pts.length; i++) {
        if (strict.has(i)) continue;
        if (hav(la, lo, pts[i][0], pts[i][1]) <= r) geo.add(i);
      }
      for (const k of pl.kw) {
        const kk = String(k).toLowerCase();
        for (let i = 0; i < names.length; i++) if (!strict.has(i) && names[i].includes(kk)) geo.add(i);
      }
    }
    const set = new Set(strict);
    for (const i of geo) set.add(i);
    return { place: pl, r, strict, geo, set };
  }

  /** UI 用：「尖沙咀：連方圓 450 米內 106 個站」／熄咗就「尖沙咀：只計站名 51 個站」 */
  function label(res, m, on) {
    if (!res || !res.place) return '';
    const p = res.place;
    const n = m != null ? m : res.set.size;
    if (on === false) return `${p.n}：只計站名 ${n} 個站`;
    const extra = p.geo ? `方圓 ${Math.round(res.r)} 米` : '站名';
    return `${p.n}：連${extra}內 ${n} 個站`;
  }

  return { build, lookup, resolve, label, hav };
});
