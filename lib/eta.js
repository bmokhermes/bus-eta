/* Pure ETA-empty-state classification: turn the operators' free-text remark
   (row.rmk) into a short, scannable status instead of a bare '—'.
   Classic script for the browser, CommonJS for `node --test`. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Eta = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const RULES = [
    [/未開|未開始|尚未開出|頭班車未/, 'notStarted', '未開頭班'],
    [/今日唔服務/, 'todayOff', '今日唔服務'],
    [/只限(於)?平日/, 'weekdayOnly', '平日先有'],
    [/服務只限於星期六|星期六[、,，]日及公眾假期|假日先有|公眾假期先有/, 'weekendOnly', '假日先有'],
    [/已收車|已過尾班|尾班.*已過|服務時間外|已結束服務/, 'ended', '已收車'],
    [/暫停服務|暫停行走|停駛|取消班次/, 'suspended', '已停駛'],
    [/網絡|連唔到|未能取得|error|failed/i, 'error', '未能取得'],
  ];

  /** row = {etas:[...], rmk:'...'} → {kind, label, short, title}.
      kind: eta | notStarted | todayOff | weekdayOnly | weekendOnly | ended | suspended | error | none.
      `short` is what the chip shows; `label`/`title` carry the full wording. */
  function statusFor(row) {
    const rmk = String((row && row.rmk) || '').trim();
    if (row && Array.isArray(row.etas) && row.etas.length) {
      return { kind: 'eta', label: '', short: '', title: rmk };
    }
    for (const [re, kind, label] of RULES) {
      if (re.test(rmk)) return { kind, label, short: label, title: rmk || label };
    }
    const short = !rmk ? '—' : (rmk.length <= 6 ? rmk : '—');
    return { kind: 'none', label: rmk || '暫無班次', short, title: rmk || '暫無班次' };
  }

  return { statusFor };
});
