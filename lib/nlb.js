/* NLB (新大嶼山巴士) helpers — pure, UMD.
   API: GET https://rt.data.gov.hk/v2/transport/nlb/stop.php?action=estimatedArrivals&routeId=&stopId=&language=tc
   Response: {estimatedArrivals:[{estimatedArrivalTime:"2026-12-15 20:10:00", routeVariantName, departed, noGPS, ...}]} */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Nlb = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  /** "梅窩碼頭 > 大澳" → {o:'梅窩碼頭', d:'大澳'} */
  function splitName(name) {
    const parts = String(name || '').split(/\s*[>＞]\s*/);
    return { o: (parts[0] || '').trim(), d: (parts[1] || '').trim() };
  }

  /** estimatedArrivals → [{eta, variant, noGPS, departed}]，時間一律 ISO 字串（港時） */
  function norm(json) {
    const rows = (json && json.estimatedArrivals) || [];
    return rows.map(r => ({
      eta: hkToIso(r.estimatedArrivalTime),
      variant: String(r.routeVariantName || ''),
      noGPS: !!r.noGPS,
      departed: !!r.departed,
    })).filter(r => r.eta);
  }

  /** "2026-12-15 20:10:00"（香港時間）→ ISO；機身可能係 UTC，所以自己補 +08:00 */
  function hkToIso(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/.exec(String(s || ''));
    if (!m) return null;
    return `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6] || '00'}+08:00`;
  }

  return { splitName, norm, hkToIso };
});
