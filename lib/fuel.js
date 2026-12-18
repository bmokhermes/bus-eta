/* Pure helpers for the fuel-station layer: local snapshot data/fuel.json
   (消費者委員會「油價資訊通」油站資料, 178 stations, 2026-12 snapshot).
   Classic script for the browser, CommonJS for `node --test`. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Fuel = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  /* fuel letters written by scripts/fetch_fuel.py */
  const FUELS = { g: '汽油', d: '柴油', l: '石油氣' };
  /* subtab filters, in display order (same shape as Parking's vehicle chips) */
  const FILTERS = [['all', '全部'], ['g', '汽油'], ['d', '柴油'], ['l', '石油氣']];

  const num = v => (v == null || v === '' ? NaN : Number(v));

  /** Snapshot rows [name, addr, lat, lon, co, fuels, hours, tel] → objects. */
  function parse(raw) {
    const out = [];
    for (const r of raw || []) {
      if (!Array.isArray(r) || r.length < 6) continue;
      const name = String(r[0] || '').trim();
      const lat = num(r[2]), lon = num(r[3]);
      if (!name || !Number.isFinite(lat) || !Number.isFinite(lon)) continue;
      out.push({
        name,
        addr: String(r[1] || '').trim(),
        lat, lon,
        co: String(r[4] || '').trim(),
        fuels: String(r[5] || '').split('').filter(c => FUELS[c]),
        hours: String(r[6] || '').trim(),
        tel: String(r[7] || '').trim(),
      });
    }
    return out;
  }

  function dist(a, b) {
    const R = 6371000;
    const dLat = ((b.lat - a.lat) * Math.PI) / 180;
    const dLon = ((b.lon - a.lon) * Math.PI) / 180;
    const la1 = (a.lat * Math.PI) / 180, la2 = (b.lat * Math.PI) / 180;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin(dLon / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(h));
  }

  /** Attach straight-line metres, drop duplicate name+addr (same site listed twice), nearest first. */
  function rank(rows, origin) {
    const seen = new Set();
    const out = [];
    for (const r of rows || []) {
      if (!r) continue;
      const k = r.name + '|' + r.addr;
      if (seen.has(k)) continue;
      seen.add(k);
      out.push(origin ? { ...r, m: dist(origin, r) } : { ...r, m: null });
    }
    out.sort((a, b) => (a.m ?? Infinity) - (b.m ?? Infinity) || a.name.localeCompare(b.name, 'zh-Hant'));
    return out;
  }

  /** Keep rows that sell the selected fuel letter ('all' / 'g' / 'd' / 'l'). */
  function filter(rows, code) {
    if (!code || code === 'all') return (rows || []).slice();
    return (rows || []).filter(r => r.fuels.includes(code));
  }

  function fuelLabels(codes) {
    const set = new Set(codes || []);
    return ['g', 'd', 'l'].filter(c => set.has(c)).map(c => FUELS[c]);
  }

  function fmtDist(m) {
    if (!Number.isFinite(m)) return '';
    return m < 1000 ? Math.round(m) + ' 米' : (m / 1000).toFixed(1) + ' 公里';
  }

  return { FUELS, FILTERS, parse, dist, rank, filter, fuelLabels, fmtDist };
});
