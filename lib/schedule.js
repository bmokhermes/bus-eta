/* Pure helpers for the TD headway snapshot (data/schedules.json).
   Classic script for the browser, CommonJS for `node --test`. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Sched = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const DAY_NAME = { wk: '平日', sa: '星期六', su: '星期日' };
  const HKT = 8 * 3600e3;                 // 班次表只有 HK 時間，唔可以用裝置時區

  /** raw JSON → Map('K|87D' → {nv,cir,var,wk,sa,su}) with `.upd`. */
  function parse(raw) {
    const m = new Map();
    const src = (raw && raw.r) || {};
    for (const k of Object.keys(src)) m.set(k.toUpperCase(), src[k]);
    m.upd = (raw && raw.upd) || '';
    return m;
  }

  /** Index row (co + route number) → schedule entry, or null. */
  function lookup(map, co, route) {
    if (!map || !co || !route) return null;
    return map.get(String(co).toUpperCase() + '|' + String(route).toUpperCase()) || null;
  }

  /** 'wk' | 'sa' | 'su' for a timestamp (HK weekday, not device weekday). */
  function dayType(ts) {
    const t = ts == null ? Date.now() : ts;
    const wd = new Date(t + HKT).getUTCDay();
    return wd === 0 ? 'su' : wd === 6 ? 'sa' : 'wk';
  }

  /** 330 → '05:30'; 1458 → '00:18' (times past midnight wrap). */
  function fmtHM(min) {
    if (min == null || !Number.isFinite(Number(min))) return '';
    const t = ((Math.round(Number(min)) % 1440) + 1440) % 1440;
    return String(Math.floor(t / 60)).padStart(2, '0') + ':' + String(t % 60).padStart(2, '0');
  }

  /** 服務段：arr = [first,last,hd,lo,hi] + 額外 [first2,last2] pairs（例如 962 回程早上＋傍晚） */
  function windows(arr) {
    if (!Array.isArray(arr) || arr.length < 2) return [];
    const out = [[Number(arr[0]), Number(arr[1])]];
    for (let i = 5; i + 1 < arr.length; i += 2) out.push([Number(arr[i]), Number(arr[i + 1])]);
    return out.filter(w => Number.isFinite(w[0]) && Number.isFinite(w[1])).sort((a, b) => a[0] - b[0]);
  }

  /** entry + day type → '平日 05:30–00:18 · 約 7 分鐘' ('' when it does not run). */
  function label(entry, day) {
    // 稀疏班次（一日 1–2 班，例 NA20 00:25／04:30）：直接列時間
    const tl = entry && entry.tl && entry.tl[day];
    if (Array.isArray(tl) && tl.length) {
      return DAY_NAME[day] + ' ' + tl.map(fmtHM).join('、');
    }
    const arr = entry && entry[day];
    if (!Array.isArray(arr) || arr.length < 2) return '';
    const wins = windows(arr);
    if (!wins.length) return '';
    const [, , hd] = arr;
    const base = DAY_NAME[day] + ' ' + wins.map(w => fmtHM(w[0]) + '–' + fmtHM(w[1])).join('、');
    if (hd == null) return base;
    const mins = Number(hd);
    return base + (mins >= 60 ? ' · 約 ' + Math.round(mins / 60) + ' 小時' : ' · 約 ' + mins + ' 分鐘');
  }

  /** Headway spread for a tooltip: '4–12 分鐘' (falls back to ''). */
  function spread(entry, day) {
    const arr = entry && entry[day];
    if (!Array.isArray(arr) || arr.length < 5) return '';
    const [, , , lo, hi] = arr;
    if (!Number.isFinite(Number(lo)) || !Number.isFinite(Number(hi)) || hi <= lo) return '';
    return lo + '–' + hi + ' 分鐘';
  }

  /** 站名比對用：去空白、去「(經…)」「(循環線)」 */
  function normName(s) {
    return String(s || '').replace(/\s+/g, '')
      .replace(/[（(]經[^）)]*[）)]/g, '').replace(/[（(]循環線[）)]/g, '');
  }

  /** 由 entry.d 揀返「呢個方向」嘅走線（GTFS route_long_name = 「起 - 終」）。
   *  forDir(entry, '屯門(龍門居)', '銅鑼灣(摩頓台)') → 嗰條走線嘅 {n, wk, sa, su}；搵唔到就 null（用返合併數）。 */
  function forDir(entry, o, d, b) {
    if (!entry || !Array.isArray(entry.d) || !entry.d.length) return null;
    /* 新格式：d 每個 entry 有 b（'O'／'I'），直接配 r.b —— 唔使靠名字，任何線都通用 */
    if (entry.d.some(v => v.b)) return entry.d.find(v => v.b === b) || null;
    const no = normName(o);
    if (no) {
      for (const v of entry.d) {
        const parts = String(v.n || '').split(/\s+[-–—]\s+/);
        const first = normName(parts[0]);
        if (first && first === no) return v;
      }
    }
    if (entry.d.length === 1) return entry.d[0];     // 得一個走線：唔理個名
    return null;
  }

  /** 今日有冇服務（entry 對唔對應今日 day type） */
  function runsDay(entry, day) {
    if (!entry) return false;
    if (Array.isArray(entry[day]) && entry[day].length >= 2) return true;
    return !!(entry.tl && Array.isArray(entry.tl[day]) && entry.tl[day].length);
  }

  /** Tags：循環線 / 特別班次（多過一個 GTFS 走線）＋ 由班次窗口推斷（早上／黃昏繁忙、只限平日、今日唔服務）。 */
  function tags(entry, day) {
    if (!entry) return [];
    const out = [];
    if (entry.cir) out.push('循環線');
    const has = k => runsDay(entry, k);
    const anyDay = has('wk') || has('sa') || has('su');
    if (day && anyDay && !has(day)) { out.push('今日唔服務'); return out; }
    const arr = day ? entry[day] : (entry.wk || entry.sa || entry.su);
    const wins = windows(arr);
    if (wins.length) {
      const morning = wins.some(w => w[1] <= 600);          // 有段最遲 10:00 前尾班
      const evening = wins.some(w => w[0] >= 960);          // 有段最早 16:00 後頭班
      const total = wins.reduce((s, w) => s + (w[1] - w[0]), 0);
      if (morning && evening) out.push('傍晚繁忙時間');        // 早晚兩段（例如 962 回程）→ 傍晚為主
      else if (morning) out.push('早上繁忙時間');
      else if (evening) out.push('傍晚繁忙時間');
      else if (total <= 180) out.push('繁忙時間');           // 只做三個鐘內
      if (!has('sa') && !has('su') && has('wk')) out.push('只限平日');
    }
    // 含特別班次 一定排最後（Bn：badge 次序要最後）
    if (Array.isArray(entry.sp) && entry.sp.length) out.push('含特別班次');
    return out;
  }

  return { DAY_NAME, parse, lookup, dayType, fmtHM, label, spread, tags, forDir, runsDay, normName, windows };
});
