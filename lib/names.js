/* Stop-name normalisation FOR GROUPING KEYS ONLY — never for display.
   Different operators write the same stop with variant characters
   (海柏花園 vs 海栢花園) or a direction suffix (屯門公路轉車站(屯門方向)),
   which splits one stop into two cards. Display names stay untouched. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Names = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const MAP = { '栢': '柏', '匯': '滙', '厠': '廁', '邨': '村' };

  function groupKey(name) {
    let s = String(name || '').normalize('NFKC').trim();
    s = s.replace(/[\s　]+/g, '');
    s = s.replace(/[(（][^()（）]*[)）]\s*$/, '');   // trailing direction note
    s = s.split('').map(c => MAP[c] || c).join('');
    return s;
  }

  return { groupKey };
});
